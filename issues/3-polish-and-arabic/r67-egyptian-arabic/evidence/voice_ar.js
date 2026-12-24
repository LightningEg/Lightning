// How much everyday spoken Egyptian does voice entry read? node voice_ar.js (LIGHTNING_ROOT for another checkout)
const path = require("path"), fs = require("fs");
let root = process.env.LIGHTNING_ROOT || __dirname;
while (!fs.existsSync(path.join(root, "pyproject.toml"))) root = path.dirname(root);
require(path.join(root, "lightning/ui/static/voice-expense.js"));
const cats=[["dining","المطاعم"],["food","الأكل والبقالة"],["move","المواصلات"],["bills","المرافق والفواتير"],["health","الصحة"],["shop","التسوق"],["fun","الترفيه"],["home","السكن والإيجار"],["edu","التعليم"],["gifts","الهدايا والتبرعات"]].map(([value,label])=>({value,label,group:"شخصي"}));
const ctx=lightningVoiceContext({today:"2026-12-23",payees:[],shops:[],categories:cats});
const T=[["دفعت خمسين جنيه ميكروباص",50,"move"],["جبت خضار بميتين وخمسين",250,"food"],["جبت خضار ب 250 جنيه",250,"food"],["فاتورة النت ستمية وخمسين",650,"bills"],["الكهربا طلعت 720 جنيه",720,"bills"],["شحنت الموبايل بمية جنيه",100,"bills"],
["دفعت الف وميتين ايجار",1200,"home"],["خمستلاف جنيه ايجار",5000,"home"],["خمس تلاف جنيه ايجار",5000,"home"],["حاسبت على القهوة 85 جنيه",85,"dining"],["حاسبت على القهوة بخمسة وتمانين",85,"dining"],
["بنزين بتلتمية جنيه",300,"move"],["فولت العربية بخمسمية",500,"move"],["ركبت اوبر بمية وعشرين",120,"move"],["تلتمية وخمسين جنيه دكتور سنان",350,"health"],["اشتريت دوا بمية وتمانين ونص",180.5,"health"],
["عشرة جنيه عيش",10,"food"],["بعشرة جنيه عيش",10,"food"],["اديت البواب عشرين جنيه",20,""],["نص باكو ايجار",500,"home"],["باكو بنزين",1000,"move"],["تلاتين الف مقدم",30000,""],["الف ونص بقالة",1500,"food"],["الف جنيه ونص",1500,""],
["تلات تلاف ونص ايجار",3500,"home"],["اول امبارح دفعت 90 جنيه تاكسي",90,"move"],["من يومين جبت لبن ب 45",45,"food"],["يوم الخميس دفعت 300 للسباك",300,""],["الخميس اللي فات 300 سباك",300,""],["انبارح جبت فراخ ب 210",210,"food"],["إمبارح جبت فراخ ب 210",210,"food"],
["صرفت حوالي متين جنيه في السوبر ماركت",200,"food"],["دفعت للمدرسة عشرة الاف جنيه",10000,"edu"],["دفعت مصاريف المدرسة عشر تلاف",10000,"edu"],["طلبنا اكل ب 340 من طلبات",340,"dining"],["فسحة العيال 600 جنيه",600,"fun"],["ربع جنيه",0.25,""],["خمسة وسبعين جنيه وتمانين قرش",75.8,""],["مية جنيه جمعية",100,""],["الف مية وخمسين جنيه هدوم",1150,"shop"],["ألفين وتلتمية وأربعين غسالة",2340,""],["دليڤري ١٥٠",150,"dining"]];
let ok=0,bad=[];for(const[t,a,c]of T){const r=lightningVoiceParse(t,ctx);const am=Number(r.amount);const cid=r.category_id||r.category||"";const good=am===a&&(!c||cid===c);if(good)ok++;else bad.push([t,'want',a,c||'-','got',r.amount,cid||'-',r.date||'',r.reason||r.ask||r.unclear||''].join(' '));}
console.log(ok+'/'+T.length);console.log(bad.join('\n'));console.log(JSON.stringify(lightningVoiceParse("بنزين ١٥٠ جنيه امبارح",ctx)));
