import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createRuntime, MODELS, NetworkError, HTTPError, sniff_image} from './video.mjs';

const input = (model = 'seedance-2.0-fast', extra = {}) => ({
    model, prompt: 'camera moves slowly', duration: 5, ...extra,
});
function runtime(extra = {}) {
    const output = [];
    const r = createRuntime({env: {}, write: text => output.push(text), flush: () => {}, ...extra});
    r.env_file = () => r.env.HEIHUZI_ENV_FILE || path.join(os.tmpdir(), 'video-gen-no-credentials', '.env');
    r.output = output;
    return r;
}
function body(r, args) {
    const [, model] = r.resolve_model(args.model);
    return JSON.parse(model.provider === 'seedance' ? r.build_seedance(model, args) : r.build_minimax(model, args));
}
test('all six documented models accept reference images and videos', () => {
    const r = runtime();
    assert.equal(Object.keys(MODELS).length, 6);
    for (const alias of Object.keys(MODELS)) {
        const request = body(r, input(alias, {reference: ['https://example.com/ref.png'], reference_video: ['https://example.com/ref.mp4']}));
        assert.deepEqual(request.content.map(item => item.type), ['text', 'image_url', 'video_url']);
    }
});
test('model-specific resolution, duration and ratio limits are checked before network calls', () => {
    const r = runtime();
    for (const args of [
        input('seedance-2.0-fast', {resolution: '1080p'}),
        input('seedance-2.0-mini', {duration: 16}),
        input('seedance-2.5', {duration: 31}),
        input('minimax-h3-max', {duration: 4}),
        input('minimax-h3', {resolution: '480P'}),
        input('minimax-h3', {duration: -1}),
        input('seedance-2.0', {ratio: '2:1'}),
        input('seedance-2.5', {first_frame: 'https://example.com/a.jpg', ratio: '16:9'}),
    ]) assert.throws(() => body(r, args));
    assert.equal(body(r, input('minimax-h3')).resolution, '768P');
    assert.equal(body(r, input('seedance-2.0', {duration: -1})).duration, -1);
    assert.equal(body(r, input('seedance-2.0', {resolution: '4K'})).resolution, '4k');
    assert.equal(body(r, input('seedance-2.5', {duration: 30})).duration, 30);
});
test('H3 alone supports tail-only; frame and reference modes cannot be mixed', () => {
    const r = runtime(), last_frame = 'https://example.com/end.png';
    const request = body(r, input('minimax-h3', {last_frame}));
    assert.equal(request.content[1].role, 'last_frame');
    assert.equal(request.ratio, undefined);
    for (const model of ['minimax-h3-max', 'seedance-2.0']) assert.throws(() => body(r, input(model, {last_frame})));
    for (const model of Object.keys(MODELS)) assert.throws(() => body(r, input(model, {
        first_frame: last_frame, reference_video: ['https://example.com/ref.mp4'],
    })));
});
test('reference counts, URLs, asset placement and duration inputs are validated', () => {
    const r = runtime(), ref = 'https://example.com/ref.png';
    assert.throws(() => body(r, input('seedance-2.0', {reference: Array(10).fill(ref)})));
    assert.equal(body(r, input('seedance-2.5', {reference: Array(30).fill(ref)})).content.length, 31);
    assert.throws(() => body(r, input('seedance-2.5', {reference: Array(31).fill(ref)})));
    assert.throws(() => body(r, input('minimax-h3', {reference_video: ['https://example.com/video']})));
    assert.throws(() => body(r, input('seedance-2.0', {reference_video: ['data:video/mp4;base64,AAAA']})));
    assert.throws(() => body(r, input('seedance-2.0', {reference_video: ['https://example.com/r.mp4'], reference_video_duration: [16]})));
    assert.throws(() => body(r, input('seedance-2.0', {first_frame: 'asset://asset-test'})));
    assert.throws(() => body(r, input('minimax-h3', {reference: ['asset://asset-test']})));
    assert.equal(body(r, input('seedance-2.5', {reference: ['asset://asset-test']})).content[1].image_url.url, 'asset://asset-test');
});
test('local images are checked, Base64 encoded and hidden in dry-run output', async t => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-gen-images-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    const file = path.join(dir, 'image.png');
    // PNG bytes are enough for this unit boundary; the separate ffprobe smoke check decodes a real image.
    fs.writeFileSync(file, Buffer.from('89504e470d0a1a0a00000000', 'hex'));
    const r = runtime({probeImage: () => ({width: 512, height: 512})});
    const request = body(r, input('minimax-h3', {first_frame: file}));
    assert.match(request.content[1].image_url.url, /^data:image\/png;base64,/);
    await r.cmd_create(input('minimax-h3', {first_frame: file, dry_run: true}));
    assert.doesNotMatch(r.output.join(''), /89504|iVBOR/);
    assert.match(r.output.join(''), /omitted/);
    r.probeImage = () => ({width: 200, height: 512});
    assert.throws(() => body(r, input('seedance-2.0', {first_frame: file})), /300/);
    r.probeImage = () => ({width: 512, height: 512});
    fs.writeFileSync(file, 'not an image');
    assert.throws(() => body(r, input('seedance-2.0', {first_frame: file})), /格式/);
});
test('supported file signatures are recognized without trusting file extensions', () => {
    const samples = [
        ['ffd8ff', 'image/jpeg'], ['89504e470d0a1a0a', 'image/png'],
        ['524946460000000057454250', 'image/webp'], ['474946383961', 'image/gif'],
        ['424d', 'image/bmp'], ['49492a00', 'image/tiff'],
        ['000000186674797068656963', 'image/heic'], ['00000018667479706d696631', 'image/heif'],
    ];
    for (const [hex, mime] of samples) assert.equal(sniff_image(Buffer.from(hex, 'hex')), mime);
});
test('oversized JSON requests fail without submission', () => {
    const r = runtime({MAX_REQUEST_BYTES: 100});
    assert.throws(() => body(r, input('seedance-2.0', {prompt: 'x'.repeat(101)})), /64 MB/);
});
test('provider-specific optional fields are explicit, not silently ignored', () => {
    const r = runtime();
    assert.equal(body(r, input('seedance-2.5', {generate_audio: false})).generate_audio, false);
    assert.equal(body(r, input('minimax-h3', {aigc_watermark: true})).aigc_watermark, true);
    assert.deepEqual(body(r, input('minimax-h3-max', {prompt_expansion_mode: 'balanced'})).extra, {prompt_expansion_mode: 'balanced'});
    assert.throws(() => body(r, input('minimax-h3', {prompt_expansion_mode: 'balanced'})));
    assert.throws(() => body(r, input('minimax-h3', {generate_audio: false})));
    assert.throws(() => body(r, input('seedance-2.0', {aigc_watermark: true})));
});
test('dry-run needs no credentials, usage or task writes and redacts embedded image data', async () => {
    const r = runtime({request: () => {throw new Error('network forbidden');}});
    r.api_key = () => {throw new Error('credential access forbidden');};
    r.task_state = () => {throw new Error('state access forbidden');};
    assert.equal(await r.main(['create', '--prompt', 'test', '--dry-run', '--model', 'minimax-h3']), 0);
    const result = JSON.parse(r.output[0]);
    assert.equal(result.dry_run, true);
    assert.equal(result.request.model, 'MiniMax-H3');
});
test('saved provider wins for unknown task prefixes; missing routing is not guessed', async () => {
    const r = runtime();
    r.task_state = async () => ({provider: 'minimax'});
    r.call = async (method, endpoint, provider) => {
        assert.equal(provider, 'minimax');
        assert.equal(endpoint, '/v2/query/video_generation/new-format-1');
        return {task: {status: 'running'}};
    };
    assert.equal((await r.fetch_status('new-format-1')).provider, 'minimax');
    r.task_state = async () => null;
    await assert.rejects(r.fetch_status('new-format-1'), /provider/);
});
test('create is never retried after a network failure', async () => {
    const r = runtime();
    let submissions = 0;
    r.spent = async () => null;
    r.call = async () => {submissions++; throw new NetworkError();};
    await assert.rejects(r.cmd_create(input()), NetworkError);
    assert.equal(submissions, 1);
});
test('successful create stores the returned task ID and canonical model parameters', async () => {
    const r = runtime();
    let saved, posts = 0;
    r.spent = async () => null;
    r.call = async (method, endpoint, provider, request) => {
        posts++;
        assert.equal(method, 'POST');
        assert.equal(endpoint, '/v2/video_generation');
        assert.equal(provider, 'minimax');
        assert.equal(JSON.parse(request).resolution, '2K');
        return {task_id: 'video_result'};
    };
    r.task_state = async (id, record) => {assert.equal(id, 'video_result'); saved = record;};
    await r.cmd_create(input('minimax-h3', {resolution: '2k'}));
    assert.equal(posts, 1);
    assert.equal(saved.provider, 'minimax');
    assert.equal(saved.resolution, '2K');
});
test('unknown result or task ID never causes a replacement submit', async () => {
    for (const response of [{}, {id: '../unsafe'}]) {
        const r = runtime();
        let posts = 0;
        r.spent = async () => null;
        r.call = async () => {posts++; return response;};
        await assert.rejects(r.cmd_create(input()));
        assert.equal(posts, 1);
    }
});
test('completed tasks retain routing and actual metadata after download', async () => {
    const r = runtime();
    let saved;
    r.task_state = async (id, record, remove) => {
        assert.notEqual(remove, true);
        if (record) saved = record;
        return {provider: 'minimax', model: 'minimax-h3', created: 1};
    };
    r.fetch_status = async (id, metadata) => {
        Object.assign(metadata, {duration: 7, resolution: '2K'});
        return {status: 'succeeded', video_url: 'https://example.com/video.mp4', usage: {output_seconds: 7}};
    };
    r.download = async () => '/output/video.mp4';
    await r.cmd_wait({task_id: 'video_test', out: '/output', timeout: 1, interval: 1, no_cost: true});
    assert.equal(saved.status, 'succeeded');
    assert.equal(saved.duration, 7);
    assert.equal(saved.file, '/output/video.mp4');
});
test('delete checks terminal state and uses the documented provider endpoint', async () => {
    const r = runtime();
    r.task_state = async () => ({provider: 'minimax', created: 1});
    let deleted = 0;
    r.fetch_status = async () => ({provider: 'minimax', status: 'running'});
    r.call = async (method, endpoint) => {assert.equal(method, 'DELETE'); assert.equal(endpoint, '/v2/video_generation/video_test'); deleted++; return {};};
    await assert.rejects(r.cmd_delete({task_id: 'video_test'}));
    assert.equal(deleted, 0);
    r.fetch_status = async () => ({provider: 'minimax', status: 'succeeded'});
    await r.cmd_delete({task_id: 'video_test'});
    assert.equal(deleted, 1);
});
test('download keeps existing videos and never sends service credentials', async t => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-gen-download-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    fs.writeFileSync(path.join(dir, 'cgt-test.mp4'), 'old');
    const r = runtime({request: async (url, options) => {
        assert.equal(options.headers.Authorization, undefined);
        fs.writeFileSync(options.target, 'new');
    }});
    const file = await r.download('https://example.com/video.mp4', dir, 'cgt-test');
    assert.equal(path.basename(file), 'cgt-test-1.mp4');
    assert.equal(fs.readFileSync(path.join(dir, 'cgt-test.mp4'), 'utf8'), 'old');
});
test('empty downloads keep old files and remove only the new partial file', async t => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-gen-empty-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    const r = runtime({request: async (url, options) => fs.writeFileSync(options.target, '')});
    fs.writeFileSync(path.join(dir, 'cgt-test.mp4'), 'old');
    await assert.rejects(r.download('https://example.com/video.mp4', dir, 'cgt-test'), /为空/);
    assert.deepEqual(fs.readdirSync(dir), ['cgt-test.mp4']);
});
test('task records persist and corrupted records are not silently replaced', async t => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-gen-state-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    const r = runtime({env: {HEIHUZI_ENV_FILE: path.join(dir, '.env')}});
    await r.task_state('new-task', {provider: 'minimax', created: 1});
    assert.equal((await r.task_state('new-task')).provider, 'minimax');
    const file = path.join(dir, 'video-tasks.json');
    fs.writeFileSync(file, 'broken json');
    await r.task_state('other-task', {provider: 'seedance', created: 2});
    assert.equal(fs.readFileSync(file, 'utf8'), 'broken json');
});
test('download failure retains task record and never creates another task', async () => {
    const r = runtime();
    r.fetch_status = async () => ({provider: 'seedance', status: 'succeeded', video_url: 'https://example.com/a.mp4'});
    r.download = async () => {throw new NetworkError();};
    r.task_state = async () => {throw new Error('must not remove or replace state');};
    await assert.rejects(r.cmd_wait({task_id: 'cgt-test', timeout: 1, out: '.'}), NetworkError);
});
test('API errors and configuration checks never echo keys or ask for them in chat', async () => {
    const key = 'test-credential-never-print';
    const r = runtime({env: {SEEDANCE_API_KEY: key},
        request: async () => {throw new HTTPError(403, JSON.stringify({error: {message: `bad ${key}`}}));}});
    assert.equal(await r.main(['status', 'cgt-test']), 1);
    assert.ok(!r.output.join('').includes(key));
    r.output.length = 0;
    await r.cmd_check();
    assert.doesNotMatch(r.output.join(''), /粘贴给我|发给我/);
});
test('provider credentials use the names without a service prefix', () => {
    const r = runtime({env: {SEEDANCE_API_KEY: 'seedance-test-value', MINIMAX_API_KEY: 'minimax-test-value'}});
    assert.equal(r.api_key('seedance'), 'seedance-test-value');
    assert.equal(r.api_key('minimax'), 'minimax-test-value');
});
test('CLI rejects incompatible inputs without making any network request', async () => {
    const r = runtime({request: () => {throw new Error('network forbidden');}});
    for (const argv of [
        ['create', '--prompt', 'test', '--model', 'seedance-2.0-mini', '--resolution', '1080p'],
        ['create', '--prompt', 'test', '--generate-audio', '--no-generate-audio'],
        ['create', '--prompt', 'test', '--reference-video', 'file:///tmp/a.mp4'],
        ['status', '../unsafe'],
        ['status', 'new-id'],
    ]) assert.notEqual(await r.main(argv), 0);
});
