// Capability limits from the service's Seedance and MiniMax create pages.
export const MODELS = {
    'seedance-2.0': {
        provider: 'seedance', id: 'doubao-seedance-2-0-260128', resolutions: ['480p', '720p', '1080p', '4k'],
        minDuration: 4, maxDuration: 15, maxImages: 9, maxVideos: 3, maxVideoSeconds: 15,
    },
    'seedance-2.0-fast': {
        provider: 'seedance', id: 'doubao-seedance-2-0-fast-260128', resolutions: ['480p', '720p'],
        minDuration: 4, maxDuration: 15, maxImages: 9, maxVideos: 3, maxVideoSeconds: 15,
    },
    'seedance-2.0-mini': {
        provider: 'seedance', id: 'doubao-seedance-2-0-mini-260615', resolutions: ['480p', '720p'],
        minDuration: 4, maxDuration: 15, maxImages: 9, maxVideos: 3, maxVideoSeconds: 15,
    },
    'seedance-2.5': {
        provider: 'seedance', id: 'doubao-seedance-2-5-260628', resolutions: ['480p', '720p', '1080p'],
        minDuration: 4, maxDuration: 30, maxImages: 30, maxVideos: 10, maxVideoSeconds: 30,
    },
    'minimax-h3-max': {
        provider: 'minimax', id: 'MiniMax-H3-Max', resolutions: ['480P', '768P'],
        minDuration: 5, maxDuration: 15, maxImages: 9, maxVideos: 3, maxVideoSeconds: 15,
    },
    'minimax-h3': {
        provider: 'minimax', id: 'MiniMax-H3', resolutions: ['768P', '2K'],
        minDuration: 4, maxDuration: 15, maxImages: 9, maxVideos: 3, maxVideoSeconds: 15, tailOnly: true,
    },
};
export const IMAGE_FORMATS = {
    seedance: ['image/jpeg', 'image/png', 'image/webp', 'image/bmp', 'image/tiff', 'image/gif', 'image/heic', 'image/heif'],
    minimax: ['image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif'],
};
const RATIOS = ['16:9', '4:3', '1:1', '3:4', '9:16', '21:9'];

export function webURL(value, {allowHTTP = false, video = false} = {}) {
    let url;
    try { url = new URL(value); } catch { throw new Error('素材需要有效的公网 HTTPS 链接。'); }
    if (!(allowHTTP ? ['http:', 'https:'] : ['https:']).includes(url.protocol) || url.username || url.password)
        throw new Error('素材需要不含登录信息的公网 HTTPS 链接。');
    if (video && !/\.(mp4|mov)$/i.test(url.pathname)) throw new Error('MiniMax 参考视频链接路径必须以 .mp4 或 .mov 结尾。');
    return url.href;
}

export function validateGeneration(model, args) {
    if (typeof args.prompt !== 'string' || !args.prompt.trim()) throw new Error('请写画面描述（--prompt）。');
    const seedance = model.provider === 'seedance';
    const duration = args.duration ?? 5;
    if (!Number.isSafeInteger(duration) ||
        (!(seedance && duration === -1) && (duration < model.minDuration || duration > model.maxDuration)))
        throw new Error(`该模型时长应为 ${model.minDuration}–${model.maxDuration} 秒${seedance ? '，或 -1 自动决定' : ''}。`);
    const resolution = args.resolution
        ? model.resolutions.find(value => value.toLowerCase() === args.resolution.toLowerCase())
        : model.resolutions[0];
    if (!resolution) throw new Error(`该模型清晰度可选：${model.resolutions.join('、')}。`);
    const references = args.reference || [], videos = args.reference_video || [];
    const hasFrames = !!(args.first_frame || args.last_frame);
    if (args.last_frame && !args.first_frame && !model.tailOnly) throw new Error('该模型尾帧必须和首帧一起使用。');
    if (hasFrames && (references.length || videos.length)) throw new Error('首尾帧不能与参考图、参考视频混用。');
    if (references.length > model.maxImages) throw new Error(`该模型最多 ${model.maxImages} 张参考图。`);
    if (videos.length > model.maxVideos) throw new Error(`该模型最多 ${model.maxVideos} 个参考视频。`);
    const durations = args.reference_video_duration || [];
    if (durations.length && durations.length !== videos.length) throw new Error('--reference-video-duration 必须与参考视频逐个对应。');
    if (durations.some(value => !Number.isFinite(value) || value < 2 || value > model.maxVideoSeconds) ||
        durations.reduce((sum, value) => sum + value, 0) > model.maxVideoSeconds)
        throw new Error(`参考视频单个至少 2 秒，合计不能超过 ${model.maxVideoSeconds} 秒。`);
    for (const url of videos) webURL(url, {video: !seedance});
    let ratio = args.ratio || (seedance ? (hasFrames ? 'adaptive' : '16:9') : hasFrames || references.length || videos.length ? null : '16:9');
    if (ratio && ![...RATIOS, ...(seedance ? ['adaptive'] : [])].includes(ratio)) throw new Error('该模型不支持这个画面比例。');
    if (model.id === 'doubao-seedance-2-5-260628' && hasFrames && ratio !== 'adaptive')
        throw new Error('Seedance 2.5 带首帧或首尾帧时只能使用 adaptive。');
    if (!seedance && hasFrames && args.ratio) throw new Error('MiniMax 首尾帧模式由图片决定比例，请省略 --ratio。');
    if (args.generate_audio !== undefined && (!seedance || typeof args.generate_audio !== 'boolean'))
        throw new Error('--generate-audio / --no-generate-audio 仅用于 Seedance。');
    if (args.aigc_watermark !== undefined && (seedance || typeof args.aigc_watermark !== 'boolean'))
        throw new Error('--aigc-watermark / --no-aigc-watermark 仅用于 MiniMax。');
    if (args.prompt_expansion_mode !== undefined &&
        (model.id !== 'MiniMax-H3-Max' || args.prompt_expansion_mode !== 'balanced'))
        throw new Error('提示词扩写仅 MiniMax-H3-Max 支持 balanced。');
    return {duration, resolution, ratio, hasFrames};
}
