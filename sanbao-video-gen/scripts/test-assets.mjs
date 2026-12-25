import test from 'node:test';
import assert from 'node:assert/strict';
import {validateAssetRequest, ASSET_ACTIONS} from './asset-requests.mjs';
import {createRuntime, HTTPError} from './video.mjs';

const bodies = {
    CreateAssetGroup: {Name: 'test', GroupType: 'AIGC'},
    GetAssetGroup: {Id: 'group-test'},
    ListAssetGroups: {Filter: {Name: 'test'}, MaxResults: 10, NextToken: 'next'},
    UpdateAssetGroup: {Id: 'group-test', Description: 'updated'},
    DeleteAssetGroup: {Id: 'group-test'},
    CreateAsset: {GroupId: 'group-test', URL: 'https://example.com/a.png', AssetType: 'Image', Name: 'test'},
    GetAsset: {Id: 'asset-test'},
    ListAssets: {Filter: {GroupIds: ['group-test'], Statuses: ['Active']}, MaxResults: 10},
    UpdateAsset: {Id: 'asset-test', Name: 'updated'},
    DeleteAsset: {Id: 'asset-test'},
};
test('all ten documented asset/group actions validate and use the action endpoint', async () => {
    const r = createRuntime({env: {}, write: () => {}});
    for (const action of ASSET_ACTIONS) {
        assert.deepEqual(validateAssetRequest(action, bodies[action]), bodies[action]);
        r.call = async (method, endpoint, provider, body) => {
            assert.equal(method, 'POST');
            assert.equal(endpoint, `/?Action=${action}&Version=2024-01-01`);
            assert.equal(provider, 'seedance');
            assert.deepEqual(body, bodies[action]);
            return {ResponseMetadata: {}, Result: {Id: 'asset-result'}};
        };
        assert.deepEqual(await r.asset_call(action, bodies[action]), {Id: 'asset-result'});
    }
});
test('asset validation rejects unknown fields, wrong IDs, names and unsupported types', () => {
    for (const [action, body] of [
        ['CreateAssetGroup', {Name: 'x'.repeat(65)}],
        ['CreateAssetGroup', {GroupType: 'Person'}],
        ['GetAsset', {Id: '../../etc'}],
        ['CreateAsset', {...bodies.CreateAsset, AssetType: 'Video'}],
        ['CreateAsset', {...bodies.CreateAsset, URL: 'file:///tmp/a.png'}],
        ['ListAssets', {Filter: {Name: 'unsupported'}}],
        ['ListAssetGroups', {MaxResults: 0}],
        ['UpdateAsset', {Id: 'asset-test'}],
        ['GetAsset', {Id: 'asset-test', ProjectName: 'other'}],
        ['CreateAsset', {...bodies.CreateAsset, portrait: true}],
    ]) assert.throws(() => validateAssetRequest(action, body));
});
test('asset envelope errors fail even on HTTP 200 and are not retried', async () => {
    const r = createRuntime({env: {}, write: () => {}});
    let calls = 0;
    r.call = async () => {calls++; return {ResponseMetadata: {Error: {Code: 'ResourceNotFound', Message: 'not found'}}};};
    await assert.rejects(r.asset_call('GetAsset', bodies.GetAsset), /ResourceNotFound/);
    assert.equal(calls, 1);
});
test('asset create forwards caller idempotency key; other actions reject it', async () => {
    const r = createRuntime({env: {}, write: () => {}});
    r.call = async (method, endpoint, provider, body, headers) => {
        assert.equal(headers['Idempotency-Key'], 'stable-attempt-1');
        return {Result: {Id: 'asset-test'}};
    };
    await r.asset_call('CreateAsset', bodies.CreateAsset, 'stable-attempt-1');
    await assert.rejects(r.asset_call('GetAsset', bodies.GetAsset, 'not-allowed'));
});
test('unready assets block paid submission', async () => {
    const r = createRuntime({env: {}, write: () => {}});
    r.asset_call = async () => ({Status: 'Processing'});
    r.spent = async () => {throw new Error('must not access billing');};
    r.call = async () => {throw new Error('must not submit');};
    await assert.rejects(r.cmd_create({model: 'seedance-2.0-mini', prompt: 'test', duration: 5, reference: ['asset://asset-test']}), /Active/);
});
test('asset rate limiting exposes Retry-After without retrying the POST', async () => {
    let attempts = 0;
    const r = createRuntime({env: {SEEDANCE_API_KEY: 'test-key'},
        request: async () => {
            attempts++;
            throw new HTTPError(429, JSON.stringify({ResponseMetadata: {Error: {Code: 'TooManyRequests', Message: 'wait'}}}), {'retry-after': '20'});
        }});
    await assert.rejects(r.asset_call('CreateAsset', bodies.CreateAsset, 'same-attempt'), /Retry-After：20/);
    assert.equal(attempts, 1);
});
