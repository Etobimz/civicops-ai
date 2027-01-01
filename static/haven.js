// Haven guides a resident to the existing form. Only that form submits cases.
(() => {
    const log = $('#haven-log');
    const actions = $('#haven-actions');
    const input = $('#ask');
    const status = $('#haven-status');
    const send = $('#haven-send');
    const panel = $('#haven-panel');
    const launcher = $('#haven-launcher');

    function openHaven() {
        if (panel.open) return;
        launcher.setAttribute('aria-expanded', 'true');
        panel.showModal();
        fitPanel();
        log.scrollTop = log.scrollHeight;
    }

    launcher.onclick = openHaven;
    $('#haven-close').onclick = () => panel.close();
    panel.addEventListener('close', () => {
        if (panel.open) return;
        launcher.setAttribute('aria-expanded', 'false');
        if (location.hash === '#service-assistant') {
            history.replaceState(history.state, '', location.pathname + location.search);
        }
    });
    panel.addEventListener('click', event => {
        if (event.target !== panel) return;
        const rect = panel.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) panel.close();
    });
    // Keep the composer above the on-screen keyboard on mobile browsers.
    function fitPanel() {
        const viewport = window.visualViewport;
        if (!viewport || !panel.open) return;
        panel.style.setProperty('--visible-height', viewport.height + 'px');
        panel.style.setProperty('--keyboard', Math.max(0, innerHeight - viewport.height - viewport.offsetTop) + 'px');
    }
    window.visualViewport?.addEventListener('resize', fitPanel);
    window.visualViewport?.addEventListener('scroll', fitPanel);

    let turn = 0;
    let draft;
    let stage;
    let sideQuestion = null;
    let currentOptions = [];
    const draftStages = new Set(['type', 'material', 'location', 'shorten', 'review']);

    function say(text, speaker = 'Haven', source = null) {
        const message = node('div', undefined, speaker === 'You' ? 'turn resident' : 'turn');
        message.append(node('strong', speaker), node('div', text));
        if (source) {
            const link = node('a', 'Source: ' + source.title + ' · ' + source.version + ' ↗');
            link.href = source.url;
            link.target = '_blank';
            link.rel = 'noopener';
            message.append(link);
        }
        log.append(message);
        log.scrollTop = log.scrollHeight;
    }

    function choices(options) {
        currentOptions = options;
        const available = draft?.category && draftStages.has(stage)
            ? [...options, ['Ask a guide question', () => pauseForQuestion(options)]]
            : options;
        actions.replaceChildren();
        for (const [label, choose] of available) {
            const button = node('button', label, 'secondary');
            button.type = 'button';
            button.onclick = () => {
                status.textContent = '';
                input.removeAttribute('aria-invalid');
                say(label, 'You');
                actions.replaceChildren();
                choose();
                if (panel.open && !input.disabled) input.focus();
            };
            actions.append(button);
        }
        log.scrollTop = log.scrollHeight;
    }

    function prompt(next, hint = 'Ask about a city service…', max = 500) {
        stage = next;
        input.placeholder = hint;
        input.maxLength = max;
        input.disabled = send.disabled = false;
        input.removeAttribute('aria-invalid');
        status.textContent = '';
    }

    function pauseForQuestion(options = currentOptions) {
        if (sideQuestion) return;
        sideQuestion = {stage, hint: input.placeholder, max: input.maxLength,
            text: input.value, options};
        input.value = '';
        prompt('side', 'Ask a city guide question…');
        say('Your request is paused. Ask about published city guidance, then return to your request.');
        choices([['Return to my request', resumeRequest]]);
    }

    function resumeRequest() {
        if (!sideQuestion) return;
        ++turn; // Ignore a guide response arriving after resuming.
        const saved = sideQuestion;
        sideQuestion = null;
        prompt(saved.stage, saved.hint, saved.max);
        input.value = saved.text;
        say('Back to your request. Your earlier answers are still here.');
        choices(saved.options);
    }

    async function askSide(text) {
        if (!sideQuestion) pauseForQuestion();
        const current = ++turn;
        input.disabled = send.disabled = true;
        status.textContent = 'Checking published city guidance…';
        try {
            const answer = await api('/haven', 'POST', {text});
            if (current !== turn) return;
            if (answer.guide?.found) say(answer.guide.message, 'Haven', answer.guide.source);
            else say('I couldn’t narrow that down to a published guide answer. Your request is still here.');
            prompt('side', 'Ask another guide question…');
        } catch {
            if (current !== turn) return;
            prompt('side', 'Retry your guide question…');
            input.value = text;
            say('I couldn’t look that up. Retry the question or return to your request.');
        }
        if (current === turn && panel.open) input.focus();
    }

    function reset() {
        sideQuestion = null;
        ++turn; // Ignore a response that arrives after Clear chat.
        log.replaceChildren();
        input.value = '';
        draft = {};
        prompt('question');
        say('Hi, I’m Haven. What do you need help with? I can look up the city guide or help prepare a request.');
        choices([
            ['Missed recycling', () => ask('My recycling was not collected.')],
            ['Blocked storm drain', () => ask('A storm drain is blocked.')],
            ['Track a request', track]
        ]);
    }

    function track() {
        // Tracking is a separate task, not consent to discard an unfinished report.
        // Keep only tab-memory draft state; the private reference stays in the tracker.
        if (draft?.category && (draftStages.has(stage) || sideQuestion)) {
            say('Your unfinished request is still here. Reopen Haven to continue it.');
        } else {
            reset();
        }
        panel.close();
        show('track');
        $('#reference').focus();
    }

    function departments(ids = []) {
        prompt('question');
        const available = services.filter(s => !ids.length || ids.includes(s.id));
        say('Which department should handle this? You can also type a new question.');
        choices(available.map(s => [s.name, () => selectService(s.id)]));
    }

    function selectService(category) {
        draft = {category, text: draft.text};
        const service = services.find(s => s.id === category);
        if (!service) {
            say('The service list is unavailable. Reload the page to try again.');
            return;
        }
        prompt('type', 'Choose or ask…');
        say('For ' + service.name + ', which request fits best?');
        choices([
            ...service.issues.map(issue => [issue.label, () => selectType(issue)]),
            ['Other or unsure', () => selectType(null)],
            ['Change department', () => departments()]
        ]);
    }

    function selectType(issue) {
        draft.issue = issue;
        draft.location = '';
        if (issue?.id === 'missed_pickup') {
            const mentioned = draft.text.match(/\b(recycling|garbage|compost)\b/gi) || [];
            if (mentioned.length === 1) {
                material(mentioned[0][0].toUpperCase() + mentioned[0].slice(1).toLowerCase());
                return;
            }
            chooseMaterial();
        } else {
            requestLocation();
        }
    }

    function chooseMaterial() {
        prompt('material', 'Recycling, garbage or compost?');
        say('Which collection was missed?');
        choices(['Recycling', 'Garbage', 'Compost', 'Unsure'].map(label =>
            [label, () => material(label)]));
    }

    function material(label) {
        if (draft.material && draft.material !== 'Unsure' && label !== 'Unsure') {
            const kinds = draft.text.match(/\b(recycling|garbage|compost)\b/gi);
            if (kinds?.length === 1 && kinds[0].toLowerCase() === draft.material.toLowerCase()) {
                draft.text = draft.text.replace(/\b(recycling|garbage|compost)\b/i, label.toLowerCase());
            }
        }
        draft.material = label;
        requestLocation();
    }

    function requestLocation() {
        if (!draft.issue?.location_prompt) return review();
        prompt('location', 'Enter a fictional location…', 160);
        say(draft.issue.location_prompt + ' Use fictional details only.');
        const options = [['Change request type', () => selectService(draft.category)]];
        if (draft.material) {
            say('Collection: ' + draft.material + '. You can change it below.');
            options.unshift(['Change collection', chooseMaterial]);
        }
        choices(options);
    }

    function review() {
        prompt('review', 'Review your request or ask a guide question…');
        const lines = [name(draft.category), draft.issue?.label, draft.material, draft.location].filter(Boolean);
        say(lines.join(' · ') + '\nNothing has been sent. You can edit the details on the request form.');
        choices([['Review request', openForm], ['Change department', () => departments()], ['Start over', reset]]);
    }

    function openForm() {
        // A resident may have left a half-completed form or an uncertain retry.
        if (requestInProgress()) {
            say('You already have a request in progress. I’ve kept your original entries. Finish that request before starting another.');
            choices([['Return to existing request', () => {
                panel.close();
                show('submit');
                $('#description').focus();
            }], ['Start over', reset]]);
            return;
        }
        const detail = draft.material && draft.material !== 'Unsure'
            && !draft.text.toLowerCase().includes(draft.material.toLowerCase()) ? ' Collection: ' + draft.material + '.' : '';
        if ((draft.text + detail).length > 500) {
            say('Please shorten the description so the collection type also fits within 500 characters.');
            prompt('shorten', 'Shorter description…', 500 - detail.length);
            input.value = draft.text;
            return;
        }
        $('#category').value = draft.category;
        syncIssueFields();
        $('#issue-type').value = draft.issue?.id || '';
        syncIssueFields();
        $('#incident-location').value = draft.location || '';
        $('#description').value = draft.text + detail;
        clearRequestErrors();
        reset();
        panel.close();
        show('submit');
        report('#request-result', 'Draft from Haven. Check your details before submitting.');
        $('#description').focus();
    }

    async function ask(text) {
        const current = ++turn;
        draft = {text};
        choices([]);
        input.disabled = send.disabled = true;
        status.textContent = 'Checking city services…';
        try {
            const answer = await api('/haven', 'POST', {text});
            if (current !== turn) return;
            prompt('question');
            if (answer.guide?.found) say(answer.guide.message, 'Haven', answer.guide.source);
            if (answer.intent === 'emergency') return;
            if (answer.intent === 'tracking') {
                choices([['Open private tracking', track]]);
            } else if (answer.intent === 'clarify') {
                say('I couldn’t narrow that down to one service.');
                departments(answer.choices);
            } else {
                if (!answer.guide.found) say('My routing suggestion is ' + name(answer.category) + '. Please check the department.');
                selectService(answer.category);
            }
        } catch {
            if (current !== turn) return;
            prompt('question');
            input.value = text;
            say('I couldn’t look that up. Your question is still here. Try again or choose a service directly.');
        } finally {
            if (current === turn && panel.open
                && document.activeElement === document.body) input.focus();
        }
    }

    $('#assistant-form').onsubmit = event => {
        event.preventDefault();
        if (send.disabled) return;
        const text = input.value.trim();
        // Current receipts are 14 bytes encoded as 19 URL-safe characters.
        // Intercept likely pasted codes before echoing or sending anything.
        const tokens = text.match(/[A-Za-z0-9_-]+/g) || [];
        if (tokens.some(token => token.length === 19 && (text === token || /[0-9_-]/.test(token)
            || (/[A-Z]/.test(token) && /[a-z]/.test(token))
            || /^(track|reference|code)\b/i.test(text)))) {
            input.value = '';
            input.removeAttribute('aria-invalid');
            status.textContent = 'That looks like a private reference. Use Track a request below. Your message was not sent.';
            input.focus();
            return;
        }
        if (stage === 'question' && /^(hello|hey|hi)[!. ]*$/i.test(text)) {
            say(text, 'You');
            input.value = '';
            say('Hi! You can choose a reply below or ask me about a city service.');
            return;
        }
        if (!text || text.length > input.maxLength || (stage !== 'location' && text.length < 3)) {
            status.textContent = 'Enter ' + (stage === 'location' ? '1' : '3') + '–' + input.maxLength + ' characters.';
            input.setAttribute('aria-invalid', 'true');
            input.focus();
            return;
        }
        input.value = '';
        input.removeAttribute('aria-invalid');
        status.textContent = '';
        const lower = text.toLowerCase();
        if (/^(start over|clear chat)$/.test(lower)) return reset();
        const match = [...actions.children].find(button => button.textContent.toLowerCase() === lower);
        if (match) return match.click();
        say(text, 'You');
        if (/\b(emergency|immediate danger|life[- ]threatening|immediate threat)\b/i.test(text)) {
            if (draft?.category && (draftStages.has(stage) || sideQuestion)) return askSide(text);
            return ask(text);
        }
        if (/^(?:how (?:do|can) i )?track (?:my |a |an )?(?:request|report|case|complaint)\b/i.test(text)) return track();
        if (stage === 'side') return askSide(text);
        if (stage === 'location') {
            if (/\?$/.test(text)) return askSide(text);
            draft.location = text;
            review();
        } else if (stage === 'shorten') {
            draft.text = text;
            review();
        } else if (stage === 'material' && /^(recycling|garbage|compost)[.!]?$/i.test(text)) {
            material(text.match(/\b(recycling|garbage|compost)\b/i)[0]);
        } else if (draft?.category && draftStages.has(stage)) {
            askSide(text);
        } else {
            ask(text);
        }
    };
    $('#ask').addEventListener('input', () => {
        if (input.hasAttribute('aria-invalid')) {
            input.removeAttribute('aria-invalid');
            status.textContent = '';
        }
    });
    $('#haven-track').onclick = track;
    $('#haven-clear').onclick = () => { reset(); input.focus(); };
    reset();
    function openFromLink() {
        if (location.hash === '#service-assistant') openHaven();
    }
    window.addEventListener('hashchange', openFromLink);
    openFromLink();
})();
