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
    for (const id of ['#stats', '#workload-table', '#admin-requests', '#activity', '#login-result', '#account-scope', '#page-status', '#queue-result', '#notice-editor', '#notice-result', '#site-checks-content', '#site-incidents']) {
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
    if (!res.ok) {
        const error = Error(typeof result.detail === 'string' ? result.detail : 'Please check your input.');
        error.details = result.detail;
        throw error;
    }
    return result;
}
function report(id,message){let el=$(id);el.replaceChildren(node('div',message,'result'))}
function show(id){document.querySelectorAll('.view').forEach(v=>v.classList.toggle('hidden',v.id!==id));window.scrollTo(0,0);if(id==='home')loadPublicNotice();if(id==='submit')syncIssueFields();if(id==='admin')loadAdmin().catch(()=>{})}
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',e=>{e.preventDefault();show(b.dataset.view)}));
let services = [];
const name = id=>services.find(s=>s.id===id)?.name||id;
async function init() {
    services = await api('/services');
    // Keep the asset URLs in the HTML so the public link scanner can check them.
    const photos = new Map([...$('#service-photos').content.querySelectorAll('img')]
        .map(image => [image.dataset.service, image]));
    for (const service of services) {
        const button = node('button', undefined, 'service');
        button.type = 'button';
        const photo = photos.get(service.id);
        if (photo) {
            const image = photo.cloneNode();
            image.addEventListener('error', () => image.remove(), {once:true});
            button.append(image);
        }
        const copy = node('span', undefined, 'service-copy');
        copy.append(node('strong', service.name), node('small', service.description),
                    node('b', 'Request service →'));
        button.append(copy);
        button.addEventListener('click', () => {
            if ($('#category').value !== service.id && requestInProgress()) {
                show('submit');
                if (!submitting && !pendingSubmission) {
                    report('#request-result', 'Your draft is still here. To change departments, use the department field on this form.');
                }
                $('#description').focus();
                return;
            }
            $('#category').value = service.id;
            show('submit');
        });
        $('#services').append(button);
        $('#category').append(new Option(service.name, service.id));
    }
}
// Keep the same random key when a submission response is lost. An edited
// report or a successful submission starts a different attempt.
let pendingSubmission = null;
// Retain only the inactive department's draft details in this tab, never storage.
const departmentDrafts = new Map();
function requestInProgress() {
    return Boolean(submitting || pendingSubmission || departmentDrafts.size || $('#description').value
        || $('#incident-location').value || $('#issue-type').value);
}
let submitting = false;
const requestFields = ['category', 'issue-type', 'incident-location', 'description'];
function clearRequestErrors() {
    $('#request-errors').replaceChildren();
    for (const field of requestFields) {
        $('#' + field).removeAttribute('aria-invalid');
        $('#' + field + '-error').textContent = '';
    }
}
function displayRequestErrors(errors) {
    clearRequestErrors();
    const list = node('ul');
    for (const field of requestFields) {
        if (!errors[field]) continue;
        const input = $('#' + field);
        input.setAttribute('aria-invalid', 'true');
        $('#' + field + '-error').textContent = errors[field];
        const link = node('a', errors[field]);
        link.href = '#' + field;
        link.onclick = event => { event.preventDefault(); input.focus(); };
        const item = node('li');
        item.append(link);
        list.append(item);
    }
    if (!list.children.length) return false;
    $('#request-errors').append(node('strong', 'Please correct the following:'), list);
    $('#' + requestFields.find(field => errors[field])).focus();
    return true;
}
function selectedIssue() {
    const service = services.find(s => s.id === $('#category').value);
    return service?.issues.find(issue => issue.id === $('#issue-type').value);
}
function syncIssueFields() {
    const category = $('#category').value;
    const service = services.find(s => s.id === category);
    const select = $('#issue-type');
    if (select.dataset.department !== category) {
        const previous = select.dataset.department;
        const location = $('#incident-location');
        if (previous && (select.value || location.value)) {
            departmentDrafts.set(previous, {issue: select.value, location: location.value});
        }
        const saved = departmentDrafts.get(category);
        departmentDrafts.delete(category);
        select.dataset.department = category;
        select.replaceChildren(new Option('Other or unsure', ''));
        for (const issue of service?.issues || []) select.add(new Option(issue.label, issue.id));
        select.value = saved?.issue || '';
        location.value = saved?.location || '';
        $('#department-draft-status').textContent = saved
            ? 'Restored your earlier request type and location for this department.'
            : departmentDrafts.size
                ? 'Earlier department details are kept in this tab. Switch back to restore them. They will not be sent to this department.'
                : '';
        clearRequestErrors();
    }
    const prompt = selectedIssue()?.location_prompt;
    $('#issue-fields').classList.toggle('hidden', !service);
    $('#location-fields').classList.toggle('hidden', !prompt);
    $('#location-help').textContent = prompt ? prompt + ' Use fictional details only. Omit personal information.' : '';
    select.disabled = submitting || !service;
    $('#incident-location').disabled = submitting || !prompt;
    $('#incident-location').required = Boolean(prompt);
}
for (const field of requestFields) {
    $('#' + field).addEventListener('input', () => {
        clearRequestErrors();
        syncIssueFields();
    });
}
$('#category').addEventListener('change', syncIssueFields);
$('#issue-type').addEventListener('change', syncIssueFields);
function submissionKey() {
    return Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2, '0')).join('');
}
$('#request-form').onsubmit = async e => {
    e.preventDefault();
    if (submitting) return;
    const category = $('#category').value;
    const description = $('#description').value.trim();
    const issue = selectedIssue();
    const issue_type = issue?.id || null;
    const incident_location = issue?.location_prompt ? $('#incident-location').value.trim() : null;
    const errors = {};
    if (!services.some(s => s.id === category)) errors.category = 'Choose a service department.';
    if (issue?.location_prompt && !incident_location) errors['incident-location'] = issue.location_prompt;
    if (incident_location && incident_location.length > 160) errors['incident-location'] = 'Use no more than 160 characters for the location.';
    if (description.length < 8 || description.length > 500) errors.description = 'Describe the issue in 8–500 characters, excluding surrounding spaces.';
    clearRequestErrors();
    if (Object.keys(errors).length) {
        $('#request-result').replaceChildren();
        displayRequestErrors(errors);
        return;
    }
    const payload = JSON.stringify([category, description, issue_type, incident_location]);
    const submit = $('#submit-request');
    try {
        if (!pendingSubmission || pendingSubmission.payload !== payload) {
            pendingSubmission = {payload, key: submissionKey()};
        }
        submitting = true;
        submit.disabled = $('#category').disabled = $('#description').disabled = true;
        syncIssueFields();
        report('#request-result', 'Submitting your report…');
        const result = await api('/requests', 'POST', {category, description, issue_type, incident_location},
                                 {'Idempotency-Key': pendingSubmission.key});
        pendingSubmission = null;
        report('#request-result', 'Submitted. Keep your tracking reference private: ' + result.id);
        const track = node('button', 'Track this request', 'secondary');
        track.type = 'button';
        track.onclick = () => { $('#reference').value = result.id; show('track'); $('#reference').focus(); };
        $('#request-result').append(track);
        if ($('#description').value.trim() === description && $('#category').value === category) {
            $('#description').value = '';
            $('#issue-type').value = '';
            $('#incident-location').value = '';
            departmentDrafts.clear();
            $('#department-draft-status').textContent = '';
        }
        $('#reference').value = result.id;
    } catch (error) {
        submitting = false;
        submit.disabled = $('#category').disabled = $('#description').disabled = false;
        syncIssueFields();
        const fieldErrors = {};
        if (Array.isArray(error.details)) {
            for (const detail of error.details) {
                const field = String(detail.loc?.at(-1) || '').replaceAll('_', '-');
                if (requestFields.includes(field) && !$('#' + field).disabled) fieldErrors[field] = detail.msg;
            }
        }
        if (displayRequestErrors(fieldErrors)) {
            report('#request-result', 'Your details are still here. Correct the fields and submit again.');
        } else {
            report('#request-result', error.message + ' Your details are still here. Retry without editing if the response was lost.');
        }
    } finally {
        submitting = false;
        submit.disabled = $('#category').disabled = $('#description').disabled = false;
        syncIssueFields();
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
function transferControls(r, mutate, controls) {
    const details = node('details', undefined, 'transfer');
    details.append(node('summary', 'Change department'));
    const form = node('form');
    const destination = node('select');
    destination.required = true;
    destination.add(new Option('Choose department', ''));
    for (const service of services) {
        if (service.id !== r.category) destination.add(new Option(service.name, service.id));
    }
    const targetLabel = node('label', 'Move to');
    targetLabel.append(destination);
    const reason = node('textarea');
    reason.required = true;
    reason.maxLength = 240;
    reason.rows = 2;
    const reasonLabel = node('label', 'Reason (admins only)');
    reasonLabel.append(reason);
    const submit = node('button', 'Move request', 'primary');
    submit.type = 'submit';
    form.append(targetLabel, reasonLabel, node('small', 'The current owner will be cleared. Status and tracking reference stay the same.'), submit);
    controls.push(destination, reason, submit);
    reason.oninput = () => reason.setCustomValidity('');
    form.onsubmit = event => {
        event.preventDefault();
        if (!reason.value.trim()) {
            reason.setCustomValidity('Enter a reason for this correction.');
            reason.reportValidity();
            return;
        }
        mutate('/department', {category:destination.value, reason:reason.value.trim()},
               'Moved to ' + name(destination.value) + '. The request is now unassigned.');
    };
    const log = node('details', undefined, 'transfer');
    const entries = node('div');
    entries.setAttribute('role', 'status');
    log.append(node('summary', 'Transfer history'), entries);
    log.ontoggle = async () => {
        if (!log.open) return;
        const view = adminView;
        entries.textContent = 'Loading…';
        try {
            const changes = await api('/admin/requests/' + encodeURIComponent(r.id) + '/department-history');
            if (view !== adminView) return;
            entries.textContent = changes.length ? '' : 'No transfers yet.';
            for (const change of changes) {
                entries.append(node('p', name(change.previous) + ' → ' + name(change.destination) +
                    ' · ' + change.actor + ' · ' + new Date(change.changed_at).toLocaleString() + ' · ' + change.reason));
            }
        } catch (error) {
            if (view === adminView) entries.textContent = error.message;
        }
    };
    details.append(form);
    return [details, log];
}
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
    $('#site-checks').classList.toggle('hidden', !isAdmin);
    $('#site-checks-content').replaceChildren();
    $('#site-incidents').replaceChildren();
    $('#workload').classList.toggle('hidden', !isAdmin);
    $('#notice-admin').classList.toggle('hidden', !isAdmin);
    $('#notice-editor').replaceChildren();
    if (isAdmin) loadNoticeEditor(view);
    $('#workload-table').replaceChildren();
    if (isAdmin) {
        const checks = m.site_checks;
        const checkPanel = $('#site-checks-content');
        if (!checks) checkPanel.append(node('p','No HTTP checks recorded. See the operator command in the README.'));
        else {
            checkPanel.append(node('p','Last scan: '+new Date(checks.checked_at).toLocaleString()+' · '+checks.origin));
            checkPanel.append(table(['Public path','HTTP','Latency','Outcome'],checks.results.map(row=>[
                row.path, row.status ?? '—', row.elapsed_ms+' ms', row.repaired ? 'Repaired on latest check' : row.outcome.replaceAll('_',' ')
            ])));
        }
        const incidentPanel = $('#site-incidents');
        for (const [key, label] of [['open','Open incidents'],['resolved','Resolved incidents']]) {
            const rows = m.site_incidents[key];
            incidentPanel.append(node('h4', label + ' (' + rows.length + ')'));
            if (!rows.length) {
                incidentPanel.append(node('p','None recorded.'));
                continue;
            }
            incidentPanel.append(table(['Public path','First failure','Failed checks','Alert recipient','Failure captured','Recovery captured'],rows.map(row=>[
                row.path, new Date(row.opened_at).toLocaleString() + ' · ' + row.first_outcome.replaceAll('_',' '),
                row.failure_count, row.recipient, new Date(row.failure_alert_at).toLocaleString(),
                row.recovery_alert_at ? new Date(row.recovery_alert_at).toLocaleString() : 'Awaiting repair'
            ])));
        }
        const byDepartment = new Map(m.workload.map(row => [row.category, row]));
        $('#workload-table').append(table(['Department', 'Open', 'Unassigned'], services.map(service => {
            const row = byDepartment.get(service.id);
            return [service.name, row?.open_count ?? 0, row?.unassigned ?? 0];
        })));
        for (const [label,value] of [['Health',h.status.toUpperCase()],[m.disposable_demo ? 'Retained API calls' : 'API requests',m.total],['Mean latency',m.avg_ms+' ms'],['Server errors',m.errors]]) {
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
        async function mutate(suffix, data, success = 'Request updated.') {
            const currentView = adminView;
            controls.forEach(control => control.disabled = true);
            let message = success;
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
        const details = node('div');
        details.append(node('div', r.description));
        if (r.issue_type) {
            const issue = services.flatMap(service => service.issues).find(i => i.id === r.issue_type);
            details.append(node('strong', 'Reported as ' + (issue?.label || r.issue_type)));
        }
        if (r.incident_location) details.append(node('div', 'Location: ' + r.incident_location));
        const department = node('div', name(r.category));
        if (isAdmin) department.append(...transferControls(r, mutate, controls));
        return [department,details,owner,s];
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
let publicNoticeRequest = 0;
let publicNoticeTimer;
async function loadPublicNotice() {
    const current = ++publicNoticeRequest;
    clearTimeout(publicNoticeTimer);
    const panel = $('#public-notice');
    const content = $('#notice-content');
    try {
        const notice = await api('/notice');
        if (current !== publicNoticeRequest) return;
        content.replaceChildren();
        panel.classList.toggle('hidden', !notice);
        if (notice) {
            content.append(node('h3', notice.title), node('p', notice.body),
                node('small', 'Expires: ' + new Date(notice.expires_at * 1000).toLocaleString()));
            publicNoticeTimer = setTimeout(loadPublicNotice, Math.max(1, Math.min(60000, notice.expires_at * 1000 - Date.now())));
        } else publicNoticeTimer = setTimeout(loadPublicNotice, 60000);
    } catch (error) {
        if (current !== publicNoticeRequest) return;
        content.replaceChildren();
        panel.classList.add('hidden');
        publicNoticeTimer = setTimeout(loadPublicNotice, 60000);
    }
}
function localDate(timestamp) {
    const date = new Date(timestamp * 1000);
    return new Date(date.getTime() - date.getTimezoneOffset()*60000).toISOString().slice(0,16);
}
async function loadNoticeEditor(view) {
    const editor = $('#notice-editor');
    try {
        const state = await api('/admin/notice');
        if (view !== adminView) return;
        const form = node('form', undefined, 'form');
        const title = node('input'); title.required = true; title.maxLength = 120;
        const body = node('textarea'); body.required = true; body.maxLength = 1200; body.rows = 4;
        const expiry = node('input'); expiry.type = 'datetime-local'; expiry.required = true;
        title.value = state.draft?.title || '';
        body.value = state.draft?.body || '';
        expiry.value = localDate(state.draft?.expires_at || (Date.now()/1000 + 86400));
        function field(label, control) { const item=node('label',label); item.append(control); return item; }
        const save = node('button','Save draft and preview','primary');
        const preview = node('div', undefined, 'panel');
        const controls = [title, body, expiry, save];
        let busy = false;
        async function change(action, payload) {
            if (busy || view !== adminView) return;
            busy = true;
            controls.forEach(c => c.disabled = true);
            try {
                await api('/admin/notice/'+action, 'POST', {...payload, expected_revision:state.revision});
                if (view !== adminView) return;
                report('#notice-result', action === 'draft' ? 'Draft saved. Preview before publishing.' : 'Website notice updated.');
                await loadNoticeEditor(view);
                loadPublicNotice();
            } catch (error) {
                if (view !== adminView) return;
                report('#notice-result', error.message);
                controls.forEach(c=>c.disabled=false);
                busy=false;
                syncPublish();
            }
        }
        function actionButton(label, action, version) {
            const button=node('button',label,'secondary'); button.type='button';
            controls.push(button); button.onclick=()=>change(action,{version_id:version}); return button;
        }
        const publish = state.draft ? actionButton('Publish saved draft','publish',state.draft.id) : null;
        function syncPublish() {
            if (!publish) return;
            publish.disabled = busy || title.value !== state.draft.title ||
                body.value !== state.draft.body || expiry.value !== localDate(state.draft.expires_at) ||
                state.draft.id === state.live?.id || state.draft.expires_at*1000 <= Date.now();
        }
        for (const input of [title,body,expiry]) input.addEventListener('input',syncPublish);
        form.onsubmit = event => {
            event.preventDefault();
            const seconds = Math.floor(new Date(expiry.value).getTime()/1000);
            if (!title.value.trim() || !body.value.trim() || !Number.isFinite(seconds)) {
                report('#notice-result','Enter a title, message and valid expiry.'); return;
            }
            change('draft',{title:title.value,body:body.value,expires_at:seconds});
        };
        form.append(field('Title',title),field('Message',body),field('Expiry (local time)',expiry),save);
        preview.append(node('h3','Saved draft preview'));
        if (state.draft) preview.append(node('strong',state.draft.title),node('p',state.draft.body),
            node('small','Expires: '+new Date(state.draft.expires_at*1000).toLocaleString()),publish);
        else preview.append(node('p','No draft saved.'));
        const live = node('div', undefined, 'panel');
        live.append(node('h3','Published notice'));
        if (state.live) live.append(node('strong',state.live.title),
            node('p',state.live.expires_at*1000 > Date.now() ? state.live.body : 'Expired; hidden from residents.'),
            actionButton('Withdraw notice','withdraw',null));
        else live.append(node('p','No published notice.'));
        const history=node('div'); history.append(node('h3','Publication history'));
        for (const entry of state.history) {
            const line=node('div');
            line.append(node('p',entry.action+' · '+(entry.title||'No notice')+' · '+new Date(entry.created).toLocaleString()));
            if (entry.version_id && entry.version_id !== state.live?.id && entry.expires_at*1000 > Date.now()) {
                line.append(node('p',entry.body),actionButton('Restore '+entry.title,'rollback',entry.version_id));
            }
            history.append(line);
        }
        const refresh=node('button','Refresh notice editor','secondary'); refresh.type='button';
        refresh.onclick=()=>loadNoticeEditor(view);
        editor.replaceChildren(form,preview,live,history,refresh);
        syncPublish();
    } catch (error) {
        if (view === adminView) report('#notice-result',error.message);
    }
}
init().catch(() => {
    report('#services', 'The service list is unavailable. Reload the page to try again.');
});
loadPublicNotice();
