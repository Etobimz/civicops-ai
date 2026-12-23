const $=s=>document.querySelector(s);const node=(tag,txt,cls)=>{let n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
let expiryTimer;
let adminView = 0;

function clearAdmin(message = '') {
    adminView++;
    clearTimeout(expiryTimer);
    for (const id of ['#stats', '#admin-requests', '#activity', '#login-result']) {
        $(id).replaceChildren();
    }
    $('#dashboard').classList.add('hidden');
    $('#logout').classList.add('hidden');
    $('#login-form').classList.remove('hidden');
    if (message) report('#login-result', message);
}

async function api(path, method = 'GET', data) {
    const view = adminView;
    const res = await fetch('/api' + path, {
        method, headers: {'Content-Type': 'application/json'},
        body: data ? JSON.stringify(data) : undefined
    });
    const result = await res.json();
    if (view === adminView && path.startsWith('/admin/') && path !== '/admin/login') {
        if (res.status === 401) {
            clearAdmin('Please sign in to continue.');
        } else if (res.headers.has('X-Session-Seconds')) {
            clearTimeout(expiryTimer);
            const seconds = Number(res.headers.get('X-Session-Seconds'));
            expiryTimer = setTimeout(() => clearAdmin('Session expired. Please sign in again.'), seconds * 1000);
        }
    }
    if (!res.ok) throw Error(typeof result.detail === 'string' ? result.detail : 'Please check your input.');
    return result;
}
function report(id,message){let el=$(id);el.replaceChildren(node('div',message,'result'))}
function show(id){document.querySelectorAll('.view').forEach(v=>v.classList.toggle('hidden',v.id!==id));window.scrollTo(0,0);if(id==='admin')loadAdmin().catch(()=>{})}
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',e=>{e.preventDefault();show(b.dataset.view)}));
let services=[];const icons={roads:'↗',waste:'♻',parks:'♧',water:'≈',permits:'▤',general:'?'};const name=id=>services.find(s=>s.id===id)?.name||id;
async function init(){services=await api('/services');services.forEach(s=>{let b=node('button',undefined,'service');b.append(node('span',icons[s.id]),node('strong',s.name),node('small',s.description),node('b','Request service →'));b.addEventListener('click',()=>{$('#category').value=s.id;show('submit')});$('#services').append(b);let o=node('option',s.name);o.value=s.id;$('#category').append(o)})}
$('#assistant-form').onsubmit=async e=>{e.preventDefault();try{let a=await api('/assistant','POST',{text:$('#ask').value});report('#assistant-result',a.message);let b=node('button','Use this service','secondary');b.onclick=()=>{$('#category').value=a.category;$('#description').value=$('#ask').value;show('submit')};$('#assistant-result').append(b)}catch(err){report('#assistant-result',err.message)}};
$('#request-form').onsubmit=async e=>{e.preventDefault();try{let a=await api('/requests','POST',{category:$('#category').value,description:$('#description').value});report('#request-result','Submitted. Keep your tracking reference private: '+a.id);$('#reference').value=a.id;$('#description').value=''}catch(err){report('#request-result',err.message)}};
$('#track-form').onsubmit=async e=>{e.preventDefault();try{let a=await api('/requests/'+encodeURIComponent($('#reference').value.trim()));report('#track-result',name(a.category)+' • '+a.status)}catch(err){report('#track-result',err.message)}};
$('#login-form').onsubmit=async e=>{e.preventDefault();try{await api('/admin/login','POST',{password:$('#password').value});$('#password').value='';await loadAdmin()}catch(err){report('#login-result',err.message)}};
function table(headers,rows){let t=node('table'),h=node('tr');headers.forEach(x=>h.append(node('th',x)));let thead=node('thead');thead.append(h);t.append(thead);let body=node('tbody');rows.forEach(row=>{let tr=node('tr');row.forEach(x=>{let td=node('td');td.append(x instanceof Node?x:document.createTextNode(String(x)));tr.append(td)});body.append(tr)});t.append(body);return t}
async function loadAdmin() {
    const view = ++adminView;
    const [m,rs,h] = await Promise.all([api('/admin/metrics'),api('/admin/requests'),api('/health')]);
    if (view !== adminView) return;
    $('#login-result').replaceChildren();
    $('#login-form').classList.add('hidden');$('#dashboard').classList.remove('hidden');$('#logout').classList.remove('hidden');$('#stats').replaceChildren();[['Health',h.status.toUpperCase()],['API requests',m.total],['Mean latency',m.avg_ms+' ms'],['Server errors',m.errors]].forEach(([l,v])=>{let s=node('div',undefined,'stat');s.append(node('small',l),node('strong',v));$('#stats').append(s)});$('#admin-requests').replaceChildren(table(['Department','Description','Status'],rs.map(r=>{let s=node('select');s.setAttribute('aria-label','Update request status');['Submitted','In progress','Resolved'].forEach(x=>{let o=node('option',x);o.value=x;s.append(o)});s.value=r.status;s.onchange=async()=>{try{await api('/admin/requests/'+r.id,'PATCH',{status:s.value});await loadAdmin()}catch(e){alert(e.message)}};return[name(r.category),r.description,s]})));$('#activity').replaceChildren(table(['Endpoint','Status','Latency'],m.recent.map(r=>[r.path,r.status,r.ms+' ms'])))}
$('#refresh').onclick = () => loadAdmin().catch(e => alert(e.message));
$('#logout').onclick = async () => {
    try {
        await api('/admin/logout', 'POST');
        clearAdmin('Signed out.');
    } catch (error) {
        alert('Sign out failed. Please try again.');
    }
};
init().catch(e => report('#assistant-result', e.message));
