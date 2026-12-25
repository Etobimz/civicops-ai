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
    for (const id of ['#stats', '#admin-requests', '#activity', '#login-result', '#account-scope', '#page-status', '#queue-result']) {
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

async function api(path, method = 'GET', data, headers = {}) {
    const view = adminView;
    const res = await fetch('/api' + path, {
        method, headers: {'Content-Type': 'application/json', ...headers},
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
// Keep the same random key when a submission response is lost. An edited
// report or a successful submission starts a different attempt.
let pendingSubmission = null;
let submitting = false;
function submissionKey() {
    return Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2, '0')).join('');
}
$('#request-form').onsubmit = async e => {
    e.preventDefault();
    if (submitting) return;
    const category = $('#category').value;
    const description = $('#description').value.trim();
    if (description.length < 8) {
        report('#request-result', 'Describe the issue in at least 8 characters, excluding surrounding spaces.');
        $('#description').focus();
        return;
    }
    const payload = JSON.stringify([category, description]);
    const submit = $('#submit-request');
    try {
        if (!pendingSubmission || pendingSubmission.payload !== payload) {
            pendingSubmission = {payload, key: submissionKey()};
        }
        submitting = true;
        submit.disabled = $('#category').disabled = $('#description').disabled = true;
        report('#request-result', 'Submitting your report…');
        const result = await api('/requests', 'POST', {category, description},
                                 {'Idempotency-Key': pendingSubmission.key});
        pendingSubmission = null;
        report('#request-result', 'Submitted. Keep your tracking reference private: ' + result.id);
        const track = node('button', 'Track this request', 'secondary');
        track.type = 'button';
        track.onclick = () => { $('#reference').value = result.id; show('track'); $('#reference').focus(); };
        $('#request-result').append(track);
        if ($('#description').value.trim() === description && $('#category').value === category) {
            $('#description').value = '';
        }
        $('#reference').value = result.id;
    } catch (error) {
        report('#request-result', error.message + ' Your details are still here. Retry without editing if the response was lost.');
    } finally {
        submitting = false;
        submit.disabled = $('#category').disabled = $('#description').disabled = false;
    }
};
let trackingView = 0;
$('#track-form').onsubmit = async e => {
    e.preventDefault();
    const view = ++trackingView;
    const reference = $('#reference').value.trim();
    try {
        const result = await api('/requests/' + encodeURIComponent(reference));
        if (view === trackingView) report('#track-result', name(result.category) + ' • ' + result.status);
    } catch (error) {
        if (view === trackingView) report('#track-result', error.message);
    }
};
$('#clear-reference').onclick = () => {
    trackingView++;
    $('#reference').value = '';
    $('#track-result').replaceChildren();
    // Remove the reference and the tracking shortcut from the earlier receipt.
    if (!submitting) $('#request-result').replaceChildren();
    $('#reference').focus();
};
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
    $('#admin-requests').replaceChildren(table(['Department','Description','Assigned to','Status'],page.items.map(r=>{
        const owner = node('div');
        const canUpdate = isAdmin || r.assignee === identity.username;
        const controls = [];
        async function mutate(suffix, data) {
            const currentView = adminView;
            controls.forEach(control => control.disabled = true);
            let message = 'Request updated.';
            try {
                await api('/admin/requests/'+encodeURIComponent(r.id)+suffix,'PATCH',
                          {...data, expected_revision:r.revision});
            } catch (error) {
                message = error.message;
            }
            if (currentView !== adminView) return;
            try {
                const refreshView = adminView + 1;
                await loadAdmin(currentBefore, pageHistory, queueSnapshot);
                if (refreshView === adminView) report('#queue-result',message);
            } catch (error) {
                report('#queue-result',message + ' Refresh the queue to continue.');
            }
        }
        if (isAdmin) {
            const select = node('select');
            select.setAttribute('aria-label','Assign request: '+r.description);
            const unassigned = node('option','Unassigned');
            unassigned.value = '';
            select.append(unassigned);
            const eligible = page.assignees.filter(a => a.department === r.category);
            for (const a of eligible) {
                const option = node('option',a.username);
                option.value = a.username;
                select.append(option);
            }
            if (r.assignee && !eligible.some(a=>a.username===r.assignee)) {
                const unavailable = node('option',r.assignee+' (unavailable)');
                unavailable.value = r.assignee;
                unavailable.disabled = true;
                select.append(unavailable);
            }
            select.value = r.assignee || '';
            select.onchange = () => mutate('/assignment',{assignee:select.value || null});
            controls.push(select);
            owner.append(select);
        } else {
            owner.append(node('div',r.assignee || 'Unassigned'));
            if (!r.assignee || r.assignee === identity.username) {
                const claim = node('button',r.assignee ? 'Release' : 'Claim','secondary');
                claim.type = 'button';
                claim.setAttribute('aria-label',(r.assignee ? 'Release request: ' : 'Claim request: ')+r.description);
                claim.onclick = () => mutate('/assignment',{assignee:r.assignee ? null : identity.username});
                controls.push(claim);
                owner.append(claim);
            }
        }
        const s = node('select');
        s.setAttribute('aria-label','Update request status: ' + name(r.category));
        for (const status of ['Submitted','In progress','Resolved']) {
            const option = node('option',status);
            option.value = status;
            s.append(option);
        }
        s.value = r.status;
        s.disabled = !canUpdate;
        if (canUpdate) controls.push(s);
        s.onchange = () => mutate('',{status:s.value});
        return [name(r.category),r.description,owner,s];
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
