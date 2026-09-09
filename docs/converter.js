"use strict";

let eras = [], months = [], eraById = new Map(), monthsByYear = new Map(), normalization = {};
const digits = {零:0,〇:0,一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9};
const units = {十:10,百:100,千:1000};
const ganzhi = Array.from({length:60}, (_, i) => "甲乙丙丁戊己庚辛壬癸"[i%10] + "子丑寅卯辰巳午未申酉戌亥"[i%12]);
const certaintyLabels = {
  "DDBC-S":"历法数据库记录", "approximate-framework":"约略年代框架",
  "proposed-xszz":"拟定年代（有学术争议）", "table-range":"帝王年表换算",
  formula:"纪年公式", "shiji-table":"《史记》年表"
};

function normalizeText(text) {
  return Array.from(String(text).normalize("NFKC")).map(c => normalization[c] || c).join("").replace(/[\s，,。．.]/g, "");
}

function chineseNumber(text) {
  let value = normalizeText(text);
  if (value === "元") return 1;
  if (/^\d+$/.test(value)) {
    const number = Number(value);
    if (number > 0) return number;
  }
  value = value.replace(/^卄/, "二十").replace(/^廿/, "二十").replace(/^卅/, "三十").replace(/^卌/, "四十");
  if (!value || Array.from(value).some(c => !(c in digits) && !(c in units))) throw new Error(`无法识别中文数字：${text}`);
  if (!Array.from(value).some(c => c in units)) return Number(Array.from(value).map(c => digits[c]).join(""));
  let number = 0, pending = 0;
  for (const c of value) c in digits ? pending = digits[c] : (number += (pending || 1) * units[c], pending = 0);
  number += pending;
  if (number < 1) throw new Error("纪年年数必须大于零。");
  return number;
}

function chineseInteger(number) {
  if (number < 1 || number > 9999) return String(number);
  const names = "零一二三四五六七八九", parts = [];
  let remainder = number, zero = false;
  for (const [divisor, unit] of [[1000,"千"],[100,"百"],[10,"十"],[1,""]]) {
    const digit = Math.floor(remainder / divisor); remainder %= divisor;
    if (digit) {
      if (zero) parts.push("零"), zero = false;
      if (!(divisor === 10 && digit === 1 && !parts.length)) parts.push(names[digit]);
      parts.push(unit);
    } else if (parts.length && remainder) zero = true;
  }
  return parts.join("");
}

function historicalAdd(year, offset) { const result = year + offset; return year < 0 && result >= 0 ? result + 1 : result; }
function historicalDistance(start, end) { return end - start - (start < 0 && end > 0 ? 1 : 0); }
function westernYear(year) { return year < 0 ? `公元前${-year}年` : `公元${year}年`; }
function westernDate(date) { return date.month == null ? westernYear(date.year) : `${westernYear(date.year)}${date.month}月${date.day}日`; }
function astronomicalYear(year) { return year > 0 ? year : year + 1; }
function historicalYear(year) { return year > 0 ? year : year - 1; }

function dateToJdn(date, calendar="gregorian") {
  if (date.month == null || date.day == null || date.year === 0 || date.month < 1 || date.month > 12 || date.day < 1 || date.day > 31) throw new Error("公元日期无效。");
  const a = Math.floor((14-date.month)/12), y = astronomicalYear(date.year)+4800-a, m = date.month+12*a-3;
  let jdn = date.day + Math.floor((153*m+2)/5) + 365*y + Math.floor(y/4) - 32083;
  if (calendar === "gregorian") jdn += -Math.floor(y/100) + Math.floor(y/400) + 38;
  const converted = jdnToDate(jdn, calendar);
  if (converted.year !== date.year || converted.month !== date.month || converted.day !== date.day) throw new Error("公元日期无效。");
  return jdn;
}

function jdnToDate(jdn, calendar="gregorian") {
  let year, month, day, c, d, e, m;
  if (calendar === "gregorian") {
    const a=jdn+32044, b=Math.floor((4*a+3)/146097); c=a-Math.floor(146097*b/4);
    d=Math.floor((4*c+3)/1461); e=c-Math.floor(1461*d/4); m=Math.floor((5*e+2)/153);
    day=e-Math.floor((153*m+2)/5)+1; month=m+3-12*Math.floor(m/10); year=100*b+d-4800+Math.floor(m/10);
  } else {
    c=jdn+32082; d=Math.floor((4*c+3)/1461); e=c-Math.floor(1461*d/4); m=Math.floor((5*e+2)/153);
    day=e-Math.floor((153*m+2)/5)+1; month=m+3-12*Math.floor(m/10); year=d-4800+Math.floor(m/10);
  }
  return {year:historicalYear(year),month,day};
}

function dayGanzhi(jdn) { return ganzhi[((jdn+49)%60+60)%60]; }
function chineseDay(day) {
  if (day <= 10) return `初${chineseInteger(day)}`;
  if (day < 20) return `十${chineseInteger(day-10)}`;
  if (day === 20) return "二十";
  if (day < 30) return `廿${chineseInteger(day-20)}`;
  return "三十";
}

function chronologyLabel(era, year) {
  if (era.record_type === "framework") return era.ruler;
  const ordinal = year === 1 ? "元" : chineseInteger(year);
  return era.record_type === "ruler" ? `${era.ruler}${ordinal}年` : `${era.era_name}${ordinal}年`;
}

function publicMatch(era, eraYear, year) {
  const label = chronologyLabel(era, eraYear);
  return {...era, era_year:eraYear, western_year:year, western_year_label:westernYear(year), chronology_label:label,
    display_label:era.record_type === "era" && !era.ruler.endsWith("纪元") ? `${era.polity} · ${era.ruler} · ${label}` : `${era.polity} · ${label}`,
    certainty_label:certaintyLabels[era.certainty] || era.certainty};
}

function chronologyNames(era) {
  if (era.record_type === "framework") return [];
  if (era.record_type === "era") return [era.era_name, ...era.era_aliases];
  const base = era.ruler.replace(/（[^）]*）/g, ""), excluded = new Set([normalizeText(era.dynasty), normalizeText(era.polity)]);
  return [...new Set([era.ruler, base, ...era.era_aliases, ...era.qualifier_aliases.filter(x => !excluded.has(normalizeText(x)))])];
}

function parseMonthDay(text) {
  let value = text.endsWith("日") ? text.slice(0,-1) : text;
  const at = value.indexOf("月"), month = value.slice(0,at), dayText = value.slice(at+1);
  if (at < 1 || !dayText || dayText.includes("月")) throw new Error("月日格式无法识别，例如可写“八月十五日”“闰五月甲子日”或“正月朔”。");
  if (dayText === "晦") return [month,"last",dayText];
  if (dayText === "朔" || dayText === "望") return [month,"number",dayText === "朔" ? 1 : 15];
  if (ganzhi.includes(dayText)) return [month,"ganzhi",dayText];
  const day = chineseNumber(dayText.startsWith("初") ? dayText.slice(1) : dayText);
  if (day > 30) throw new Error("中国历月的日期只能在初一至三十之间。");
  return [month,"number",day];
}

function monthNumber(name) {
  const leapType=name.startsWith("闰")?1:name.startsWith("后")?2:0, base=leapType?name.slice(1):name;
  if ({正:1,冬:11,腊:12}[base]) return [{正:1,冬:11,腊:12}[base],leapType];
  try { const number=chineseNumber(base); return number>=1&&number<=12?[number,leapType]:null; } catch { return null; }
}

function findMonths(era, eraYear, requested) {
  const candidates=monthsByYear.get(`${era.id}:${eraYear}`)||[], exact=candidates.filter(m=>normalizeText(m.month_name)===requested);
  if (exact.length) return exact;
  const parsed=monthNumber(requested); return parsed ? candidates.filter(m=>m.month_number===parsed[0]&&m.leap_type===parsed[1]) : [];
}

function resolveDays(month, kind, value) {
  const last=month.start_from+month.last_jdn-month.first_jdn;
  if (kind === "last") return [last];
  if (kind === "number") return value>=month.start_from&&value<=last?[value]:[];
  return Array.from({length:last-month.start_from+1},(_,i)=>month.start_from+i).filter(day=>dayGanzhi(month.first_jdn+day-month.start_from)===value);
}

function datedMatch(base, month, day, calendar) {
  const jdn=month.first_jdn+day-month.start_from, gregorian=jdnToDate(jdn), julian=jdnToDate(jdn,"julian"), selected=calendar==="gregorian"?gregorian:julian;
  const last=month.start_from+month.last_jdn-month.first_jdn, terms=[];
  if(day===1)terms.push("朔"); if(day===15)terms.push("望"); if(day===last)terms.push("晦");
  return {...base,precision:"day",jdn,month_name:month.month_name,month_label:`${month.month_name}月`,day,day_label:chineseDay(day),day_ganzhi:dayGanzhi(jdn),traditional_day_terms:terms,
    gregorian_date_label:westernDate(gregorian),julian_date_label:westernDate(julian),western_year:selected.year,western_year_label:westernYear(selected.year),western_date_label:westernDate(selected)};
}

function convert(query, calendar) {
  const cleaned=normalizeText(query), yearMatch=cleaned.match(/(元|[0-9零〇一二两三四五六七八九十百千廿卄卅卌]+)年/);
  if(!yearMatch)throw new Error("请输入中国历史纪年，例如“金大定二十三年”或“周宣王三年”。");
  const eraYear=chineseNumber(yearMatch[1]), start=yearMatch.index, prefix=cleaned.slice(0,start), remainder=cleaned.slice(start+yearMatch[0].length), named=[];
  for(const era of eras)for(const name of chronologyNames(era)){const n=normalizeText(name);if(prefix.endsWith(n)){named.push([era,prefix.slice(0,-n.length)]);break;}}
  if(!named.length)throw new Error("数据中没有找到这个历史纪年。商代早期只有年代框架，不能可靠换算具体王年。");
  const qualified=named.filter(([era,q])=>!q||era.qualifier_aliases.some(a=>normalizeText(a)===q));
  if(!qualified.length)throw new Error(`限定词与该纪年不匹配。现有候选：${named.map(([e])=>`${e.polity}·${e.ruler}`).join("、")}`);
  const valid=qualified.map(x=>x[0]).filter(e=>eraYear>=e.start_era_year&&eraYear<=e.end_era_year);
  if(!valid.length)throw new Error("年数超出已知使用范围。");
  const yearMatches=valid.map(e=>publicMatch(e,eraYear,historicalAdd(e.start_year,eraYear-e.start_era_year)));
  if(!remainder)return {status:yearMatches.length===1?"ok":"ambiguous",matches:yearMatches};
  const [requested,kind,value]=parseMonthDay(remainder), matches=[]; let unavailable=false;
  valid.forEach((era,i)=>{
    if(!monthsByYear.has(`${era.id}:${eraYear}`)){matches.push({...yearMatches[i],precision:"year"});unavailable=true;return;}
    const monthMatches=findMonths(era,eraYear,requested);if(!monthMatches.length)throw new Error(`${chronologyLabel(era,eraYear)}没有找到“${requested}月”的可靠记录。`);
    const resolved=monthMatches.flatMap(month=>resolveDays(month,kind,value).map(day=>datedMatch({...yearMatches[i]},month,day,calendar)));
    if(!resolved.length)throw new Error(`${chronologyLabel(era,eraYear)}${requested}月中没有有效的该日期或干支日。`);matches.push(...resolved);
  });
  return {status:matches.length===1?"ok":"ambiguous",matches,precision_note:unavailable?"部分或全部候选的月、日无可靠数据；相应结果仅换算到年份。":undefined};
}

function parseWesternDate(text) {
  const value=normalizeText(text), bce=value.match(/^(?:公元前|前|BCE?)(\d+)(?:年(?:(\d{1,2})月(\d{1,2})日?)?)?$/i), ce=value.match(/^(?:公元)?(\d+)(?:年(?:(\d{1,2})月(\d{1,2})日?)?)?$/), iso=value.match(/^(-?\d+)(?:-(\d{1,2})-(\d{1,2}))?$/), match=bce||ce||iso;
  if(!match)throw new Error("请输入公元年份或日期，例如“1183”“前138年”或“1183-09-15”。");
  const year=bce?-Number(match[1]):Number(match[1]), month=match[2]==null?null:Number(match[2]), day=match[3]==null?null:Number(match[3]);
  if(year===0)throw new Error("历史纪年没有公元0年。");if((month==null)!==(day==null))throw new Error("日期必须同时包含月和日。");return {year,month,day};
}

function reverseYear(year) {
  const matches=eras.filter(e=>year>=e.start_year&&year<=e.end_year).map(e=>publicMatch(e,historicalDistance(e.start_year,year)+e.start_era_year,year));
  return {status:matches.length?"ok":"not_found",matches};
}

function reverseDate(date, calendar) {
  if(date.month==null)return reverseYear(date.year);
  const jdn=dateToJdn(date,calendar), matches=[];
  for(const month of months)if(month.first_jdn<=jdn&&jdn<=month.last_jdn&&eraById.has(month.chronology_id)){
    const era=eraById.get(month.chronology_id), day=month.start_from+jdn-month.first_jdn;
    matches.push(datedMatch(publicMatch(era,month.era_year,jdnToDate(jdn).year),month,day,calendar));
  }
  if(matches.length)return {status:"ok",matches};
  return {...reverseYear(jdnToDate(jdn).year),precision_note:"该日期的月、日无可靠数据；以下仅按年份列出可能的中国历史纪年。"};
}

const esc=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function render(target,data){
  if(data.status==="error")return target.innerHTML=`<p class="error">${esc(data.message)}</p>`;
  if(!data.matches.length)return target.innerHTML="<p>当前数据集中没有对应记录。</p>";
  target.innerHTML=data.matches.map(m=>{const exact=m.precision==="day",chinese=exact?`${m.display_label}${m.month_label}${m.day_label}`:m.display_label,terms=exact&&m.traditional_day_terms.length?` · ${m.traditional_day_terms.join("、")}`:"",dates=exact?`${m.gregorian_date_label}（推算格里高利历） · ${m.julian_date_label}（推算儒略历）`:"";return `<p class="answer"><strong>${esc(exact?m.western_date_label:m.western_year_label)}</strong>${esc(chinese)}${exact?`<span class="meta"><span class="tag">${esc(m.day_ganzhi)}日</span>${esc(terms)}</span><span class="meta">${esc(dates)}</span>`:""}<span class="meta"><span class="tag">${esc(m.certainty_label)}</span>${m.notes?esc(m.notes):""}</span></p>`;}).join("");
  if(data.precision_note)target.insertAdjacentHTML("afterbegin",`<p>${esc(data.precision_note)}</p>`);if(data.status==="ambiguous")target.insertAdjacentHTML("afterbegin","<p>存在多个候选，请加入政权或帝王名消歧：</p>");
}

function run(target,operation){try{render(target,operation());}catch(error){render(target,{status:"error",message:error.message});}}
document.querySelector("#era-form").addEventListener("submit",event=>{event.preventDefault();run(document.querySelector("#era-result"),()=>convert(document.querySelector("#era").value,document.querySelector("#era-calendar").value));});
document.querySelector("#year-form").addEventListener("submit",event=>{event.preventDefault();run(document.querySelector("#year-result"),()=>reverseDate(parseWesternDate(document.querySelector("#year").value),document.querySelector("#year-calendar").value));});

fetch("data.json").then(response=>{if(!response.ok)throw new Error("历表载入失败");return response.json();}).then(data=>{
  const hydrate=(fields,rows)=>rows.map(row=>Object.fromEntries(fields.map((field,index)=>[field,row[index]])));
  eras=hydrate(data.eraFields,data.eras);months=hydrate(data.monthFields,data.months);normalization=data.normalization;eraById=new Map(eras.map(e=>[e.id,e]));
  for(const month of months){const key=`${month.chronology_id}:${month.era_year}`;if(!monthsByYear.has(key))monthsByYear.set(key,[]);monthsByYear.get(key).push(month);}
  document.querySelectorAll("button").forEach(button=>button.disabled=false);document.querySelector("#era-result").textContent="";
}).catch(error=>document.querySelector("#era-result").innerHTML=`<p class="error">${esc(error.message)}，请稍后刷新页面。</p>`);
