const $ = (id) => document.getElementById(id);
const tokenKey = "voice-library-token";
const incomingToken = new URLSearchParams(location.hash.slice(1)).get("token");
if (incomingToken) {
  sessionStorage.setItem(tokenKey, incomingToken);
  history.replaceState(null, "", "/");
}
const token = document.querySelector('meta[name="voice-library-session"]')?.content || sessionStorage.getItem(tokenKey) || "";
const groupNames = {emotion:"情绪标签",delivery:"说话方式标签",rhythm:"节奏标签",pitch:"音高标签",volume:"音量标签",vocal:"独立人声"};
const textPresets = [
  {id:"greeting", name:"简短问候", text:"你好呀，很高兴见到你！"},
  {id:"default", name:"默认短句", text:null},
  {id:"sentence", name:"较长句", text:"清晨的阳光洒进教室，孩子们翻开书本，跟着老师的声音，一步一步读懂故事，也慢慢发现学习的乐趣。"},
  {id:"paragraph", name:"单段讲解", text:"写作文时，不知道从哪里开始？先想清楚你要写谁、发生了什么，再按照开头、经过和结尾整理内容。用一句话介绍主题，用几个细节讲清过程，最后写下自己的感受。这样，一篇完整的小作文就有了清晰的框架。"},
  {id:"two-paragraphs", name:"两段叙述", text:"周末，我们带着画本来到公园。湖面很安静，树叶在风里轻轻摇晃，小朋友们围坐在草地上，认真观察眼前的景色。\n\n回到家后，大家把看到的、听到的写进日记。原来，只要多留心，平常的一天也能成为一个有趣的故事。"},
  {id:"three-paragraphs", name:"三段口播", text:"孩子写英语作文，总是对着题目发呆？\n\n这份学习笔记，把常用的写作思路整理成四种模型。从介绍人物到描述活动，每一种都有清晰的结构，帮助孩子先理顺思路，再尝试表达。\n\n每天练习一小段，积累词句，也积累信心。让写作从有话可说开始。"},
  {id:"english", name:"英文短段", text:"Good morning! Today, we will learn how to tell a simple story. Start with an idea, add a few details, and share how you feel."},
  {id:"ssml-pause", name:"SSML · 句中停顿 500ms（百炼）", provider:"bailian", mode:"ssml",
    text:'<speak>先读第一段。<break time="500ms"/>停顿之后，再读第二段。</speak>'},
];
let providers = [], current = "", records = [], drafts = {}, checking = 0, timer, busy = false;
let preferenceTimer, ready = false, savingPreferences = Promise.resolve();
let preferenceRevision = 0;
const filters = {};
const active = () => providers.find((p) => p.id === current);
function preferenceState() {
  drafts[current] = payload(false);
  filters[current] = {voiceSearch:$("voice-search").value,sampleSearch:$("sample-search").value};
  preferenceRevision = Math.max(preferenceRevision + 1, Date.now() * 1000);
  return {version:1,current,revision:preferenceRevision,drafts:Object.fromEntries(Object.entries(drafts).map(([id,form]) =>
    [id,{form,voiceSearch:filters[id]?.voiceSearch || "",sampleSearch:filters[id]?.sampleSearch || ""}]))};
}
function savePreferences() {
  clearTimeout(preferenceTimer);
  if (!ready) return;
  const state = preferenceState();
  savingPreferences = savingPreferences.then(() => api("/api/preferences",state)).catch(() => {
    $("status").className = "state error";
    $("status").textContent = "选择未能保存，请检查本机服务后重试。";
  });
}
function rememberChoices() {
  if (!ready) return;
  clearTimeout(preferenceTimer);
  preferenceTimer = setTimeout(savePreferences,150);
}
function node(tag, text, attrs = {}) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  return element;
}
async function api(path, body) {
  const response = await fetch(path, {
    headers: {"X-Session-Token": token, ...(body ? {"Content-Type":"application/json"} : {})},
    ...(body ? {method:"POST",body:JSON.stringify(body)} : {}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "请求失败");
  return result;
}
function pathValue(data, path) {
  return path.split(".").reduce((value, key) => value?.[key], data);
}
function putPath(data, path, value) {
  const keys = path.split(".");
  for (const key of keys.slice(0,-1)) data = data[key] ||= {};
  data[keys.at(-1)] = value;
}
function nativeValues(strict = true) {
  const value = {};
  for (const entry of active().modelInputs.fields) {
    const input = document.querySelector(`[data-model-path="${entry.path}"]`);
    if (!input) continue;
    if (entry.type === "boolean") {
      if (!input.indeterminate) putPath(value,entry.path,input.checked);
      continue;
    }
    if (!input.value.trim()) continue;
    let item = input.value.trim();
    if (entry.type === "json") {
      try {item = JSON.parse(item);} catch {
        if (strict) throw new Error(`${entry.label}：JSON 格式不正确`);
      }
    } else if (entry.type === "language") item = [item];
    else if (entry.type === "number" || entry.type === "integer" || typeof entry.values?.[0] === "number") item = Number(item);
    putPath(value,entry.path,item);
  }
  return value;
}
function drawNativeFields(value = {}) {
  $("model-fields").replaceChildren();
  for (const entry of active().modelInputs.fields) {
    if (entry.path === "enable_ssml") continue;
    const id = `native-${entry.path.replaceAll(".","-")}`;
    const field = node("div",undefined,{class:`field ${entry.type === "json" ? "wide" : ""}`});
    let input;
    if (entry.type === "enum") {
      input = node("select");
      input.append(node("option",entry.default === undefined ? "未设置" : `未设置 · 请求默认 ${entry.default}`,{value:""}),
        ...entry.values.map((value) => node("option",String(value),{value})));
    } else if (entry.type === "json") {
      input = node("textarea",undefined,{rows:"2"});
    } else input = node("input",undefined,{type:entry.type === "boolean" ? "checkbox" :
      ["number","integer"].includes(entry.type) ? "number" : "text"});
    input.id = id;
    input.dataset.modelPath = entry.path;
    input.title = entry.path;
    for (const key of ["min","max","step"]) if (entry[key] !== undefined) input.setAttribute(key,entry[key]);
    input.placeholder = entry.placeholder || (entry.default !== undefined ? `默认 ${entry.default}` : "未设置");
    const saved = pathValue(value,entry.path);
    if (entry.type === "boolean") {
      input.checked = saved ?? entry.default;
      input.indeterminate = saved === undefined;
      field.classList.add("checkfield");
      const label = node("label",undefined,{for:id});
      label.append(input,node("span",`${entry.label}（默认${entry.default ? "开启" : "关闭"}）`));
      field.append(label);
    } else {
      input.value = saved === undefined ? "" : entry.type === "language" ? saved.join(",") :
        entry.type === "json" && typeof saved !== "string" ? JSON.stringify(saved,null,2) : saved;
      field.append(node("label",entry.label,{for:id}),input);
    }
    $("model-fields").append(field);
  }
  $("model-unavailable").textContent = Object.values(active().modelInputs.unavailable || {}).join(" ");
}
function drawTextPresets() {
  $("text-preset").replaceChildren(
    ...textPresets.filter((preset) => !preset.provider || preset.provider === current).map((preset) =>
      node("option",`${preset.name} · ${[...preset.text].length} 字符`,{value:preset.id})),
    node("option","自定义文案",{value:"custom"}),
  );
}
function payload(strict = true) {
  const value = {
    provider: current, voice:$("voice").value, speed:Number($("speed-number").value),
    pause_after:Number($("pause-after").value),
    model_params:nativeValues(strict), input_mode:$("input-mode").value,
    text:$("text").value, instructions:$("instructions").value, take:$("take").value,
    vocal_position:document.querySelector('input[name="position"]:checked').value,
  };
  for (const group of Object.keys(groupNames)) value[group] = $(group)?.value || "";
  return value;
}
function restore(value = {}) {
  const provider = active();
  const fallbackVoice = provider.voices.some((v) => v.id === provider.defaultVoice) ?
    provider.defaultVoice : provider.voices[0]?.id || "";
  value = {voice:fallbackVoice,text:window.sampleText,speed:1,take:"1",...value};
  if (!provider.voices.some((v) => v.id === value.voice)) value.voice = fallbackVoice;
  $("voice-search").value = "";
  drawVoices(value.voice);
  for (const group of Object.keys(groupNames)) if ($(group)) $(group).value = value[group] || "";
  $("speed").value = $("speed-number").value = value.speed || 1;
  $("pause-after").value = value.pause_after ?? 0;
  $("instructions").value = value.instructions || "";
  $("text").value = value.text;
  $("input-mode").value = value.input_mode || (value.model_params?.enable_ssml ? "ssml" : "text");
  drawNativeFields(value.model_params || {});
  textMode();
  syncTextPreset();
  $("take").value = value.take || "1";
  document.querySelector(`input[name="position"][value="${value.vocal_position === "start" ? "start" : "end"}"]`).checked = true;
  voiceMeta();
  scheduleCheck();
  rememberChoices();
}
function drawVoices(preferred = $("voice").value) {
  const query = $("voice-search").value.toLocaleLowerCase();
  const voices = active().voices.filter((v) => JSON.stringify(v).toLocaleLowerCase().includes(query));
  $("voice").replaceChildren(...voices.map((v) => node("option",`${v.name}${v.language ? " · " + v.language : ""}`,{value:v.id})));
  if (voices.some((v) => v.id === preferred)) $("voice").value = preferred;
  $("voice-count").textContent = `${voices.length} 个`;
  voiceMeta();
}
function voiceMeta() {
  const voice = active()?.voices.find((v) => v.id === $("voice").value);
  $("voice-meta").textContent = voice ? `${voice.scenes.join(" / ")} · ${voice.id}` : "无匹配音色";
  const supported = voice?.instructionSupported !== false;
  $("instructions").disabled = !supported;
  if (!supported) $("instructions").value = "";
  $("instructions").placeholder = supported ? "温暖自然，像老师在讲解，句尾稍作停顿" : "该音色不支持表达指令";
}
function switchPlatform(id) {
  if (current) {
    drafts[current] = payload(false);
    filters[current] = {voiceSearch:$("voice-search").value,sampleSearch:$("sample-search").value};
  }
  current = id;
  const provider = active();
  for (const button of $("platforms").children) button.setAttribute("aria-selected", String(button.dataset.id === id));
  $("platform-heading").textContent = `${provider.name} · 声音组合`;
  $("subtitle").textContent = `${provider.model} · 目录 ${provider.checkedOn}`;
  const notices = [];
  if (!provider.credentialAvailable) notices.push("尚未配置 API Key");
  if (!provider.workspaceAvailable) notices.push("尚未配置百炼工作空间 ID");
  if (!provider.modelMatches) notices.push("已保存模型与此音色目录不一致");
  $("account").textContent = notices.join(" · ");
  $("account").hidden = notices.length === 0;
  $("controls").replaceChildren();
  for (const [group, name] of Object.entries(groupNames)) {
    const options = provider.controls[group] || [];
    if (!options.length) continue;
    const field = node("div",undefined,{class:"field"});
    const select = node("select",undefined,{id:group});
    select.append(node("option","默认",{value:""}),...options.map((o) => node("option",o.name,{value:o.tag})));
    field.append(node("label",name,{for:group}),select);
    $("controls").append(field);
  }
  $("vocal-position-field").hidden = !provider.controls.vocal?.length;
  drawTextPresets();
  restore(drafts[id] || {voice:provider.defaultVoice, text:window.sampleText, speed:1, take:"1"});
  $("voice-search").value = filters[id]?.voiceSearch || "";
  drawVoices(drafts[id]?.voice || provider.defaultVoice);
  $("sample-search").value = filters[id]?.sampleSearch || "";
  $("status").textContent = "";
  drawSamples();
  rememberChoices();
}
function scheduleCheck() {
  clearTimeout(timer);
  checking++;
  const text = $("input-mode").value === "ssml" ? new DOMParser().parseFromString(
    `<root>${$("text").value}</root>`,"application/xml").documentElement.textContent : $("text").value;
  $("text-count").textContent = `${[...text].length}/150`;
  $("cache-state").textContent = "";
  $("request-view").textContent = "等待参数检查";
  timer = setTimeout(check, 250);
}
function syncTextPreset() {
  const text = $("text").value.trim();
  $("text-preset").value = textPresets.find((preset) => preset.text === text)?.id || "custom";
}
async function check() {
  const version = ++checking;
  if (!$("voice").value || !$("text").value.trim()) return;
  try {
    const result = await api("/api/check",payload());
    if (version !== checking) return;
    $("cache-state").textContent = result.cached ? "已缓存 · 播放不发起收费请求" :
      result.wouldMakeRequests === 0 ? "已有语音 · 调整停顿不发起收费请求" : "新组合 · 生成会调用付费接口";
    $("generate").textContent = result.cached ? "播放已有试听" : "生成并试听";
    $("request-view").textContent = JSON.stringify({modelRequest:result.modelRequest,localProcessing:result.localProcessing},null,2);
  } catch (error) {
    if (version === checking) {
      $("cache-state").textContent = error.message;
      $("request-view").textContent = error.message;
    }
  }
}
function audioUrl(fingerprint) {
  return `/audio/${fingerprint}/audio.wav?token=${encodeURIComponent(token)}`;
}
function labels(record) {
  const provider = providers.find((p) => p.id === record.provider);
  const map = Object.fromEntries(Object.values(provider?.controls || {}).flat().map((v) => [v.tag,v.name]));
  return Object.values(record.controls || {}).flat().map((tag) => map[tag] || tag).join(" / ") || "默认表达";
}
function parameterDetails(record) {
  const provider = providers.find((p) => p.id === record.provider);
  const details = node("details",undefined,{class:"parameters"});
  details.append(node("summary","完整参数"));
  const list = node("dl");
  const add = (name, value) => list.append(node("dt",name),node("dd",value));
  add("平台",provider?.name || record.provider);
  add("模型",record.model);
  add("音色",record.voiceName || record.voice);
  add("音色 ID",record.voice);
  add("语速",`${record.speed}×`);
  add("本地追加尾部静音",`${record.pause_after ?? 0} 秒`);
  add("输入格式",record.input_mode === "ssml" || record.model_params?.enable_ssml ? "SSML" : "普通文本");
  for (const entry of provider?.modelInputs.fields || []) {
    const value = pathValue(record.model_params,entry.path);
    if (value !== undefined) add(entry.label,typeof value === "object" ? JSON.stringify(value,null,2) : String(value));
  }
  for (const [group, name] of Object.entries(groupNames)) {
    const options = provider?.controls[group] || [];
    const tags = record.controls?.[group] || [];
    if (!options.length && !tags.length) continue;
    add(name,tags.map((tag) => {
      const entry = options.find((option) => option.tag === tag);
      return entry ? `${entry.name} [${tag}]` : tag;
    }).join(" / ") || "默认");
  }
  if (record.controls?.vocal?.length) add("独立人声位置",record.vocalPosition === "start" ? "句首" : "句尾");
  add("情绪与表达指令",record.instructions || "未填写");
  add("版本",record.take);
  add("试听文案",record.text);
  if (record.region) add("地域",record.region);
  if (record.workspace) add("业务空间",record.workspace);
  add("字词时间戳",record.words?.length ? `${record.words.length} 条 · 平台返回` : "未返回");
  add("实际请求",record.modelRequest ? JSON.stringify(record.modelRequest,null,2) : "历史记录未保存请求体");
  details.append(list);
  return details;
}
function drawSamples() {
  const query = $("sample-search").value.toLocaleLowerCase();
  const samples = records.filter((r) => r.provider === current && JSON.stringify({...r,labels:labels(r)}).toLocaleLowerCase().includes(query));
  $("sample-count").textContent = String(samples.length);
  $("results").replaceChildren();
  if (!samples.length) {
    $("results").append(node("div","暂无试听记录",{class:"empty"}));
    return;
  }
  for (const [index, record] of samples.entries()) {
    const row = node("article",undefined,{class:"result","data-fingerprint":record.fingerprint});
    const top = node("div",undefined,{class:"result-top"});
    const tools = node("div",undefined,{class:"record-tools"});
    tools.append(node("span",`${record.durationSeconds.toFixed(2)} 秒`,{class:"meta"}));
    for (const [action, symbol, title] of [
      ["up","↑","上移试听记录"],["down","↓","下移试听记录"],["delete","×","删除试听记录"],
    ]) {
      const button = node("button",symbol,{type:"button",class:`record-icon ${action === "delete" ? "remove" : ""}`,
        title,"aria-label":title});
      button.disabled = busy || (action !== "delete" && (Boolean(query) ||
        (action === "up" ? index === 0 : index === samples.length - 1)));
      if (query && action !== "delete") button.title = "清除筛选后调整顺序";
      button.addEventListener("click",() => manageRecord(record,action));
      tools.append(button);
    }
    top.append(node("strong",record.voiceName || record.voice),tools);
    const player = node("audio",undefined,{controls:"",preload:"none",src:audioUrl(record.fingerprint)});
    const links = node("div",undefined,{class:"result-links"});
    const download = node("a","下载 WAV",{href:audioUrl(record.fingerprint),download:`${record.provider}-${record.voiceName || record.voice}-${record.take}.wav`});
    const reuse = node("button","恢复此组合",{class:"smallbtn",type:"button",title:"恢复音色和全部试听参数"});
    reuse.addEventListener("click",() => {
      const value = {voice:record.voice,speed:record.speed,text:record.text,instructions:record.instructions,
        model_params:record.model_params || {}, input_mode:record.input_mode || (record.model_params?.enable_ssml ? "ssml" : "text"),
        pause_after:record.pause_after ?? 0,
        take:record.take,vocal_position:record.vocalPosition};
      for (const group of Object.keys(groupNames)) value[group] = record.controls[group]?.join(",") || "";
      restore(value);
      $("composer").scrollIntoView({behavior:"smooth",block:"start"});
    });
    links.append(download,reuse,node("span",record.createdAt.slice(0,10),{class:"meta"}));
    if (record.providerAudio) links.append(node("a","接口原始音频",{
      href:audioUrl(record.fingerprint).replace("/audio.wav",`/${record.providerAudio.file}`),download:record.providerAudio.file}));
    row.append(top,node("div",`${labels(record)} · ${record.speed}× · 本地静音 ${record.pause_after ?? 0} 秒 · 版本 ${record.take}`,{class:"meta"}));
    if (record.instructions) row.append(node("div",record.instructions,{class:"meta"}));
    row.append(node("p",record.text),player,links,parameterDetails(record));
    $("results").append(row);
  }
}
async function manageRecord(record, action) {
  if (busy) return;
  busy = true;
  const scrollTop = $("results").scrollTop;
  const selectedDetails = [...document.querySelectorAll(".result")].filter((row) => row.querySelector("details")?.open).map((row) => row.dataset.fingerprint);
  for (const button of document.querySelectorAll(".record-icon")) button.disabled = true;
  try {
    const result = await api(`/api/samples/${action === "delete" ? "delete" : "move"}`,{
      fingerprint:record.fingerprint,...(action === "delete" ? {} : {direction:action}),
    });
    records = result.samples;
    $("status").className = "state good";
    $("status").textContent = action === "delete" ? "试听记录已移至本地回收目录" : "记录顺序已保存";
  } catch (error) {
    $("status").className = "state error";
    $("status").textContent = error.message;
  } finally {
    busy = false;
    drawSamples();
    for (const row of document.querySelectorAll(".result")) if (selectedDetails.includes(row.dataset.fingerprint)) row.querySelector("details").open = true;
    $("results").scrollTop = scrollTop;
  }
}
async function refreshSamples() {
  records = (await api("/api/samples")).samples;
  drawSamples();
}
document.addEventListener("play",(event) => {
  if (event.target.tagName === "AUDIO") for (const player of document.querySelectorAll("audio")) if (player !== event.target) player.pause();
},true);
$("voice-search").addEventListener("input",() => {drawVoices();scheduleCheck();});
$("voice").addEventListener("change",voiceMeta);
$("sample-search").addEventListener("input",drawSamples);
$("sample-search").addEventListener("input",rememberChoices);
$("speed").addEventListener("input",() => {$("speed-number").value = $("speed").value;});
$("speed-number").addEventListener("input",() => {$("speed").value = $("speed-number").value;});
$("text").addEventListener("input",syncTextPreset);
function escapeXml(text) {
  return text.replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
}
function textMode() {
  const ssml = $("input-mode").value === "ssml";
  $("text").maxLength = ssml ? 2000 : 150;
  $("text").rows = ssml || $("text").value.includes("\n") ? 6 : 3;
}
$("input-mode").addEventListener("change",() => {
  if ($("input-mode").value === "ssml" && !$("text").value.trim().startsWith("<speak")) {
    $("text").value = `<speak>${escapeXml($("text").value)}</speak>`;
  } else if ($("input-mode").value === "text" && $("text").value.trim().startsWith("<speak")) {
    const parsed = new DOMParser().parseFromString(`<root>${$("text").value}</root>`,"application/xml");
    if (!parsed.querySelector("parsererror")) $("text").value = parsed.documentElement.textContent;
  }
  textMode();
  syncTextPreset();
  scheduleCheck();
});
$("text-preset").addEventListener("change",() => {
  const preset = textPresets.find((item) => item.id === $("text-preset").value);
  if (preset) {
    $("input-mode").value = preset.mode || "text";
    $("text").value = preset.text;
    if (preset.mode === "ssml") {
      for (const group of Object.keys(groupNames)) if ($(group)) $(group).value = "";
    }
  }
  else $("text").focus();
  textMode();
  scheduleCheck();
});
$("form").addEventListener("input",scheduleCheck);
$("form").addEventListener("input",rememberChoices);
$("form").addEventListener("change",() => {scheduleCheck();savePreferences();});
window.addEventListener("pagehide",() => {
  if (!ready) return;
  clearTimeout(preferenceTimer);
  fetch("/api/preferences",{method:"POST",keepalive:true,
    headers:{"X-Session-Token":token,"Content-Type":"application/json"},
    body:JSON.stringify(preferenceState())}).catch(() => {});
});
$("refresh").addEventListener("click",() => refreshSamples().catch((e) => {$("status").textContent=e.message;}));
$("form").addEventListener("submit",async (event) => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  $("generate").disabled = true;
  $("status").className = "state";
  $("status").textContent = "正在处理…";
  try {
    const submitted = payload();
    const result = await api("/api/preview",submitted);
    await refreshSamples();
    $("status").textContent = result.cached ? "已播放缓存试听" :
      result.networkRequestsMade === 0 ? "停顿已调整，未调用收费接口" : "试听已保存";
    $("status").className = "state good";
    if (submitted.provider === current) {
      const fingerprint = result.audio.split(/[\\/]/).at(-2);
      const player = [...document.querySelectorAll(".result")].find((r) => r.dataset.fingerprint === fingerprint)?.querySelector("audio");
      if (player) await player.play().catch(() => {$("status").textContent = "试听已保存，点击播放器播放";});
    }
    scheduleCheck();
  } catch (error) {
    $("status").className = "state error";
    $("status").textContent = error.message;
  } finally {
    busy = false;
    $("generate").disabled = false;
  }
});
async function init() {
  let preferenceWarning = "";
  const [data, saved] = await Promise.all([api("/api/catalog"),
    api("/api/preferences").catch(() => {
      preferenceWarning = "上次选择暂时无法读取，已使用默认设置。";
      return {preferences:null};
    })]);
  providers = data.providers;
  const preferences = saved.preferences;
  preferenceRevision = preferences?.revision || 0;
  for (const [id,draft] of Object.entries(preferences?.drafts || {})) {
    drafts[id] = draft.form;
    filters[id] = {voiceSearch:draft.voiceSearch,sampleSearch:draft.sampleSearch};
  }
  window.sampleText = data.sampleText;
  textPresets.find((preset) => preset.id === "default").text = data.sampleText;
  for (const provider of providers) {
    const tab = node("button",provider.name,{type:"button",role:"tab","aria-selected":"false","aria-controls":"composer"});
    tab.dataset.id = provider.id;
    tab.addEventListener("click",() => switchPlatform(provider.id));
    $("platforms").append(tab);
  }
  switchPlatform(providers.some((p) => p.id === preferences?.current) ? preferences.current : providers[0].id);
  ready = true;
  if (preferenceWarning) $("status").textContent = preferenceWarning;
  await refreshSamples();
}
init().catch((error) => {$("account").hidden=false;$("account").textContent=error.message;});
