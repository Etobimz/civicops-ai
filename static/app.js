const $=s=>document.querySelector(s);const node=(tag,txt,cls)=>{let n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
let expiryTimer;
let adminView = 0;
let currentBefore = null;
let pageHistory = [];
let nextBefore = null;
let queueSnapshot = null;

function clearAdmin(message = '') {
    adminView++;
    clearTimeout(expiryTimer);
    for (const id of ['#stats', '#admin-requests', '#activity', '#login-result', '#account-scope', '#page-status']) {
        $(id).replaceChildren();
    }
    currentBefore = nextBefore = queueSnapshot = null;
    pageHistory = [];
    $('#previous-page').disabled = $('#next-page').disabled = true;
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
$('#assistant-form').onsubmit=async e=>{e.preventDefault();try{let a=await api('/assistant','POST',{text:$('#ask').value});report('#assistant-result',a.message);let b=node('button','Use this service','secondary');b.onclick=()=>{$('#category').value=a.category;$('#description').value=$('#ask').value.trim();show('submit');if($('#description').value.length<8){report('#request-result','Add more detail before submitting (at least 8 characters).');$('#description').focus()}};$('#assistant-result').append(b)}catch(err){report('#assistant-result',err.message)}};
$('#request-form').onsubmit=async e=>{e.preventDefault();try{const description=$('#description').value.trim();if(description.length<8){report('#request-result','Describe the issue in at least 8 characters, excluding surrounding spaces.');$('#description').focus();return}let a=await api('/requests','POST',{category:$('#category').value,description});report('#request-result','Submitted. Keep your tracking reference private: '+a.id);$('#reference').value=a.id;$('#description').value=''}catch(err){report('#request-result',err.message)}};
$('#track-form').onsubmit=async e=>{e.preventDefault();try{let a=await api('/requests/'+encodeURIComponent($('#reference').value.trim()));report('#track-result',name(a.category)+' • '+a.status)}catch(err){report('#track-result',err.message)}};
$('#login-form').onsubmit=async e=>{e.preventDefault();try{await api('/admin/login','POST',{username:$('#username').value.trim(),password:$('#password').value});$('#password').value='';await loadAdmin()}catch(err){report('#login-result',err.message)}};
function table(headers,rows){let t=node('table'),h=node('tr');headers.forEach(x=>h.append(node('th',x)));let thead=node('thead');thead.append(h);t.append(thead);let body=node('tbody');rows.forEach(row=>{let tr=node('tr');row.forEach(x=>{let td=node('td');td.append(x instanceof Node?x:document.createTextNode(String(x)));tr.append(td)});body.append(tr)});t.append(body);return t}
async function loadAdmin(before = null, history = [], snapshot = null) {
    const view = ++adminView;
    const identity = await api('/admin/session');
    if (view !== adminView) return;
    const isAdmin = identity.role === 'admin';
    const params = new URLSearchParams();
    if (before !== null) params.set('before',before);
    if (snapshot !== null) params.set('snapshot',snapshot);
    const query = params.size ? '?' + params.toString() : '';
    const [page, m, h] = await Promise.all([
        api('/admin/requests' + query),
        isAdmin ? api('/admin/metrics') : Promise.resolve(null),
        isAdmin ? api('/health') : Promise.resolve(null)
    ]);
    if (view !== adminView) return;
    currentBefore = before;
    pageHistory = history;
    nextBefore = page.next_before;
    queueSnapshot = page.snapshot;
    $('#login-result').replaceChildren();
    $('#login-form').classList.add('hidden');
    $('#dashboard').classList.remove('hidden');
    $('#logout').classList.remove('hidden');
    $('#account-scope').textContent = isAdmin ? 'Administrator · All departments' : 'Service staff · ' + name(identity.department);
    $('#stats').replaceChildren();
    $('#activity').replaceChildren();
    $('#operations-metrics').classList.toggle('hidden', !isAdmin);
    if (isAdmin) {
        for (const [label,value] of [['Health',h.status.toUpperCase()],['API requests',m.total],['Mean latency',m.avg_ms+' ms'],['Server errors',m.errors]]) {
            const stat = node('div',undefined,'stat');
            stat.append(node('small',label),node('strong',value));
            $('#stats').append(stat);
        }
        $('#activity').replaceChildren(table(['Endpoint','Status','Latency'],m.recent.map(r=>[r.path,r.status,r.ms+' ms'])));
    }
    $('#admin-requests').replaceChildren(table(['Department','Description','Status'],page.items.map(r=>{
        const s = node('select');
        s.setAttribute('aria-label','Update request status: ' + name(r.category));
        for (const status of ['Submitted','In progress','Resolved']) {
            const option = node('option',status);
            option.value = status;
            s.append(option);
        }
        s.value = r.status;
        s.onchange = async () => {
            const currentView = adminView;
            s.disabled = true;
            try {
                await api('/admin/requests/'+encodeURIComponent(r.id),'PATCH',{status:s.value});
                if (currentView === adminView) await loadAdmin(currentBefore, pageHistory, queueSnapshot);
            } catch (error) {
                s.value = r.status;
                if (currentView === adminView) alert(error.message);
            } finally { s.disabled = false; }
        };
        return [name(r.category),r.description,s];
    })));
    $('#page-status').textContent = 'Page ' + (history.length + 1) + ' · ' + page.items.length + ' requests' + (page.items.length ? '' : ' · No requests on this page');
    $('#previous-page').disabled = history.length === 0;
    $('#next-page').disabled = nextBefore === null;
}
$('#previous-page').onclick = () => {
    if (pageHistory.length) loadAdmin(pageHistory.at(-1), pageHistory.slice(0,-1), queueSnapshot).catch(e=>alert(e.message));
};
$('#next-page').onclick = () => {
    if (nextBefore !== null) loadAdmin(nextBefore, [...pageHistory,currentBefore], queueSnapshot).catch(e=>alert(e.message));
};
$('#refresh').onclick = () => loadAdmin(currentBefore,pageHistory,queueSnapshot).catch(e => alert(e.message));
$('#refresh-queue').onclick = () => loadAdmin().catch(e => alert(e.message));
$('#logout').onclick = async () => {
    try {
        await api('/admin/logout', 'POST');
        clearAdmin('Signed out.');
    } catch (error) {
        alert('Sign out failed. Please try again.');
    }
};
init().catch(e => report('#assistant-result', e.message));
