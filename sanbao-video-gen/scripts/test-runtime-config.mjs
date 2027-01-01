import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {loadRuntimeConfig} from './runtime-config.mjs';

test('public template works when local config is absent; local config is preserved and errors do not reset it', t => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'video-gen-config-'));
    t.after(() => fs.rmSync(root, {recursive: true, force: true}));
    fs.mkdirSync(path.join(root, 'config'));
    const url = pathToFileURL(path.join(root, 'scripts', 'video.mjs'));
    const fields = {api_base_url: 'string', credential_file: 'string'};
    const example = {api_base_url: 'https://code.heihuzi.ai', credential_file: '~/.config/sanbao-video-gen/.env'};
    fs.writeFileSync(path.join(root, 'config', 'runtime.example.json'), JSON.stringify(example));
    assert.deepEqual(loadRuntimeConfig(url, fields).settings, example);
    const local = path.join(root, 'config', 'runtime.json');
    const custom = {api_base_url: 'https://custom.example', credential_file: 'custom.env'};
    fs.writeFileSync(local, JSON.stringify(custom));
    assert.deepEqual(loadRuntimeConfig(url, fields).settings, custom);
    fs.writeFileSync(local, '{broken');
    assert.throws(() => loadRuntimeConfig(url, fields));
    assert.equal(fs.readFileSync(local, 'utf8'), '{broken');
    fs.writeFileSync(local, JSON.stringify({...custom, key: 'forbidden-field'}));
    assert.throws(() => loadRuntimeConfig(url, fields));
});
