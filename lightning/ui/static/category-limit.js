// A category's limit: what is typed shows in its own way's button, as typed. Nothing is worked out here.
document.addEventListener('input',e=>{const f=e.target.closest('[data-limit] [data-for]');if(!f)return;
const b=f.form.querySelector(`[data-way="${f.dataset.for}"]`);if(b)b.textContent=(f.value.trim()||'0')+(f.dataset.for==='percent'?'%':'')});
