import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';

export function loadRuntimeConfig(moduleURL, fields) {
    const root = path.resolve(path.dirname(fileURLToPath(moduleURL)), '..');
    let settings;
    const local = path.join(root, 'config', 'runtime.json');
    const source = fs.existsSync(local) ? local : path.join(root, 'config', 'runtime.example.json');
    try {
        settings = JSON.parse(fs.readFileSync(source, 'utf8').replace(/^\uFEFF/, ''));
    } catch {
        throw new Error('无法读取运行配置，请检查 config/runtime.json 或 runtime.example.json 的 JSON 格式。');
    }
    if (!settings || typeof settings !== 'object' || Array.isArray(settings) ||
        Object.keys(settings).some(key => !Object.hasOwn(fields, key)) ||
        Object.entries(fields).some(([key, type]) => typeof settings[key] !== type)) {
        throw new Error('config/runtime.json 字段缺失、类型错误或包含未知字段。');
    }
    const resolvePath = value => {
        if (!value) return '';
        const expanded = value === '~' ? os.homedir() : /^~[/\\]/.test(value) ? path.join(os.homedir(), value.slice(2)) : value;
        return path.resolve(root, expanded);
    };
    return {settings, resolvePath};
}
