import {webURL} from './model-specs.mjs';

export const ASSET_ACTIONS = [
    'CreateAssetGroup', 'GetAssetGroup', 'ListAssetGroups', 'UpdateAssetGroup', 'DeleteAssetGroup',
    'CreateAsset', 'GetAsset', 'ListAssets', 'UpdateAsset', 'DeleteAsset',
];
const id = (value, prefix) => typeof value === 'string' && new RegExp(`^${prefix}-[A-Za-z0-9_-]+$`).test(value);
const string = (value, max) => typeof value === 'string' && [...value].length <= max;

export function validateAssetRequest(action, body) {
    if (!ASSET_ACTIONS.includes(action)) throw new Error('不支持的素材操作。');
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new Error('素材参数必须为 JSON 对象。');
    const group = action.endsWith('AssetGroup') || action === 'ListAssetGroups';
    const operation = action.replace(/AssetGroups?$/, '').replace(/Assets?$/, '');
    const allowed = {
        Create: group ? ['Name', 'GroupType', 'Description', 'ProjectName'] : ['GroupId', 'URL', 'AssetType', 'Name', 'ProjectName'],
        Get: ['Id', 'ProjectName'], Delete: ['Id', 'ProjectName'],
        Update: group ? ['Id', 'Name', 'Description', 'ProjectName'] : ['Id', 'Name', 'ProjectName'],
        List: ['Filter', 'MaxResults', 'NextToken', 'ProjectName'],
    }[operation];
    if (Object.keys(body).some(key => !allowed.includes(key))) throw new Error('素材参数包含该操作不支持的字段。');
    if (body.ProjectName !== undefined && body.ProjectName !== 'default') throw new Error('ProjectName 只支持 default。');
    if (body.Name !== undefined && !string(body.Name, 64)) throw new Error('Name 必须为不超过 64 字的字符串。');
    if (body.Description !== undefined && !string(body.Description, 300)) throw new Error('Description 必须为不超过 300 字的字符串。');
    if (['Get', 'Update', 'Delete'].includes(operation) && !id(body.Id, group ? 'group' : 'asset')) throw new Error('素材或素材组 Id 格式无效。');
    if (operation === 'Update' && !Object.hasOwn(body, 'Name') && !Object.hasOwn(body, 'Description')) throw new Error('请指定要修改的 Name 或 Description。');
    if (body.GroupType !== undefined && body.GroupType !== 'AIGC') throw new Error('GroupType 只能为 AIGC。');
    if (operation === 'Create' && !group) {
        if (!id(body.GroupId, 'group') || body.AssetType !== 'Image') throw new Error('创建素材需要 GroupId 和 AssetType=Image。');
        webURL(body.URL, {allowHTTP: true});
    }
    if (body.MaxResults !== undefined && (!Number.isSafeInteger(body.MaxResults) || body.MaxResults <= 0)) throw new Error('MaxResults 必须为正整数。');
    if (body.NextToken !== undefined && typeof body.NextToken !== 'string') throw new Error('NextToken 必须为字符串。');
    if (body.Filter !== undefined) {
        const filter = body.Filter;
        if (!filter || typeof filter !== 'object' || Array.isArray(filter) ||
            Object.keys(filter).some(key => !(group ? ['Name'] : ['GroupIds', 'Statuses']).includes(key))) throw new Error('Filter 字段无效。');
        if (filter.Name !== undefined && !string(filter.Name, 64)) throw new Error('Filter.Name 格式无效。');
        if (filter.GroupIds !== undefined && (!Array.isArray(filter.GroupIds) || filter.GroupIds.some(value => !id(value, 'group')))) throw new Error('Filter.GroupIds 格式无效。');
        if (filter.Statuses !== undefined && (!Array.isArray(filter.Statuses) || filter.Statuses.some(value => typeof value !== 'string' || !value))) throw new Error('Filter.Statuses 格式无效。');
    }
    return body;
}
