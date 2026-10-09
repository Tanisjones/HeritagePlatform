/*
 * Heritage Platform package runtime (hp-player) — V3 Fase 1B.
 *
 * One self-contained script, no dependencies, used by every exported package
 * (SCORM 1.2, SCORM 2004 4th ed., cmi5) and when opened outside an LMS.
 *
 *  - Renders the unit's blocks (window.HP_UNIT) one by one.
 *  - Grades questions client-side (same rules as the platform server).
 *  - Talks to the LMS: completion/success/score are REPORTED WHEN THEY HAPPEN,
 *    every answer is a cmi.interactions entry, progress is resumable
 *    (suspend_data).
 *  - "LMS + study" packages (window.HP_CONFIG.study) ask for consent and, only
 *    if granted, also send xAPI statements to the platform LRS (dual
 *    reporting). Declining changes nothing in the LMS experience.
 */
(function (global) {
  'use strict';

  var TEXT = {
    es: {
      start: 'Empezar', next: 'Siguiente', prev: 'Anterior', finish: 'Finalizar', check: 'Comprobar',
      correct: '¡Correcto!', incorrect: 'No es correcto.', pending: 'Respuesta registrada; la revisará el docente.',
      progress: 'Paso {n} de {total}', score: 'Puntuación: {raw} de {max}', done: 'Has terminado la unidad.',
      minutes: 'min', answerPlaceholder: 'Escribe tu respuesta', trueLabel: 'Verdadero', falseLabel: 'Falso',
      consentTitle: 'Participación en un estudio', consentRead: 'He leído la información.',
      consentAdult: 'Soy mayor de edad.', accept: 'Acepto participar', decline: 'No participar',
      consentNote: 'Participar es voluntario y no cambia nada en la actividad.',
      withdraw: 'Retirar mi participación en el estudio', withdrawn: 'Has retirado tu participación.',
      fieldTask: 'Tarea de campo', discussion: 'Para comentar', openOnPlatform: 'Abrir en la plataforma',
      vizUnavailable: 'Esta visualización no está disponible fuera de la plataforma.', vizCount: '{n} elementos',
      vizOpen: 'Ver la visualización interactiva',
      licence: 'Licencia',
      consentPending: 'Tu decisión se enviará en cuanto haya conexión.',
      consentOutdated: 'El estudio ha cambiado su información: avisa a tu docente para que actualice la actividad.',
      alreadyParticipating: 'Ya participas en el estudio desde otra sesión.',
    },
    en: {
      start: 'Start', next: 'Next', prev: 'Back', finish: 'Finish', check: 'Check',
      correct: 'Correct!', incorrect: 'Not correct.', pending: 'Answer saved; your teacher will review it.',
      progress: 'Step {n} of {total}', score: 'Score: {raw} of {max}', done: 'You have finished the unit.',
      minutes: 'min', answerPlaceholder: 'Type your answer', trueLabel: 'True', falseLabel: 'False',
      consentTitle: 'Taking part in a study', consentRead: 'I have read the information.',
      consentAdult: 'I am an adult.', accept: 'I agree to take part', decline: 'Do not take part',
      consentNote: 'Taking part is voluntary and changes nothing in the activity.',
      withdraw: 'Withdraw from the study', withdrawn: 'You have withdrawn.',
      fieldTask: 'Field task', discussion: 'To discuss', openOnPlatform: 'Open on the platform',
      vizUnavailable: 'This visualization is not available outside the platform.', vizCount: '{n} items',
      vizOpen: 'Open the interactive visualization',
      licence: 'Licence',
      consentPending: 'Your decision will be sent as soon as you are online.',
      consentOutdated: 'The study information changed: ask your teacher to update the activity.',
      alreadyParticipating: 'You already take part in the study from another session.',
    },
  };

  // ---------------------------------------------------------------------------
  // Pure helpers (exported for tests)
  // ---------------------------------------------------------------------------

  function uuid() {
    if (global.crypto && global.crypto.randomUUID) return global.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  function norm(text) {
    return String(text == null ? '' : text).trim().toLowerCase().split(/\s+/).join(' ');
  }

  /** Same rules as ActivityQuestion.grade on the server: returns
   *  {correct: true|false|null(needs a human), response}. */
  function grade(question, response) {
    var choices = question.choices || [];
    if (question.question_type === 'multiple_choice') {
      var given = Array.isArray(response)
        ? response.map(String).filter(function (v, i, all) { return all.indexOf(v) === i; }).sort() : [];
      var expected = choices.filter(function (c) { return c.correct; }).map(function (c) { return String(c.id); }).sort();
      return { correct: given.join('|') === expected.join('|'), response: given };
    }
    if (question.question_type === 'single_choice') {
      var right = choices.filter(function (c) { return c.correct; })[0];
      return { correct: !!right && String(response) === String(right.id), response: String(response) };
    }
    if (question.question_type === 'true_false') {
      return { correct: norm(response) === norm(question.correct_response), response: norm(response) };
    }
    var text = String(response == null ? '' : response).trim();
    if (!norm(question.correct_response)) return { correct: null, response: text };
    return { correct: norm(text) === norm(question.correct_response), response: text };
  }

  function pointsOf(q) {
    return typeof q.points === 'number' ? q.points : 1;  // 0 is a valid weight
  }

  /** Short answers without an expected answer need the teacher: the package
   *  can't grade them, so they don't count towards its score. */
  function autoGradable(q) {
    return q.question_type !== 'short_answer' || !!norm(q.correct_response);
  }

  function scoreOf(unit, answers) {
    var raw = 0, max = 0, gradable = 0, pending = 0;
    questionsOf(unit).forEach(function (q) {
      var a = answers[q.id];
      if (!autoGradable(q)) { if (a) pending += 1; return; }
      var points = pointsOf(q);
      max += points;
      if (!a) return;
      gradable += 1;
      if (a.correct) raw += points;
    });
    return { raw: raw, max: max, scaled: max ? Math.round((raw / max) * 10000) / 10000 : null,
      answered: gradable, pending: pending };
  }

  function questionsOf(unit) {
    var out = [];
    (unit.activities || []).forEach(function (a) { (a.questions || []).forEach(function (q) { out.push(q); }); });
    return out;
  }

  function isoDuration(seconds) {
    return 'PT' + Math.max(0, Math.round(seconds)) + 'S';
  }

  function scorm12Time(seconds) {
    var s = Math.max(0, Math.round(seconds));
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
    function pad(n, w) { n = String(n); while (n.length < w) n = '0' + n; return n; }
    return pad(h, 4) + ':' + pad(m, 2) + ':' + pad(r, 2);
  }

  /** CMIIdentifier for SCORM 1.2 (no spaces, ≤255, alphanumerics/_/-). */
  function scorm12Id(value) {
    return String(value).replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 255);
  }

  function interactionType(q) {
    if (q.question_type === 'true_false') return 'true-false';
    if (q.question_type === 'short_answer') return 'fill-in';
    return 'choice';
  }

  /** suspend_data payload. Compact (answers keyed by question position) and
   *  ALWAYS valid JSON within `limit` (SCORM 1.2 allows 4096 characters):
   *  when too long, free-text responses are dropped first — progress,
   *  correctness and consent are never cut. */
  function packState(state, unit, limit) {
    var ids = unit ? questionsOf(unit).map(function (q) { return q.id; }) : Object.keys(state.answers);
    function build(textLimit) {
      var answers = {};
      Object.keys(state.answers).forEach(function (id) {
        var key = ids.indexOf(id);
        if (key < 0) return;
        var a = state.answers[id];
        var r = a.response;
        var value = Array.isArray(r) ? r : String(r == null ? '' : r).slice(0, textLimit);
        answers[key] = [value, a.correct === null ? 2 : a.correct ? 1 : 0];
      });
      return JSON.stringify({ v: 2, i: state.index, a: answers, c: state.consent, t: state.token || null,
        r: state.registration, d: state.done ? 1 : 0 });
    }
    var steps = [200, 60, 0];
    var packed = build(steps[0]);
    for (var n = 1; limit && packed.length > limit && n < steps.length; n++) packed = build(steps[n]);
    return packed;
  }

  function unpackState(text, unit) {
    try {
      var s = JSON.parse(text);
      if (!s || s.v !== 2) return null;
      var ids = unit ? questionsOf(unit).map(function (q) { return q.id; }) : [];
      var answers = {};
      Object.keys(s.a || {}).forEach(function (key) {
        var pair = s.a[key];
        var id = ids[parseInt(key, 10)] || key;
        answers[id] = { response: pair[0], correct: pair[1] === 2 ? null : pair[1] === 1 };
      });
      return { index: s.i || 0, answers: answers, consent: s.c || null, token: s.t || null,
        registration: s.r || null, done: !!s.d };
    } catch (e) {
      return null;
    }
  }

  // ---------------------------------------------------------------------------
  // LMS adapters
  // ---------------------------------------------------------------------------

  function findApi(win, name) {
    var tries = 0;
    while (win && tries < 10) {
      try { if (win[name]) return win[name]; } catch (e) { /* cross-origin frame */ }
      if (win.parent && win.parent !== win) { win = win.parent; tries += 1; continue; }
      break;
    }
    try { if (global.opener && global.opener[name]) return global.opener[name]; } catch (e) { /* ignore */ }
    return null;
  }

  function Scorm2004(api) {
    this.api = api;
    this.kind = 'scorm2004';
    this.stateLimit = 64000;
    this.n = 0;
  }
  Scorm2004.prototype = {
    start: function () {
      this.api.Initialize('');
      this.n = parseInt(this.api.GetValue('cmi.interactions._count'), 10) || 0;
      if (this.api.GetValue('cmi.completion_status') === 'not attempted') {
        this.api.SetValue('cmi.completion_status', 'incomplete');
      }
      return Promise.resolve();
    },
    learner: function () {
      return { id: this.api.GetValue('cmi.learner_id'), name: this.api.GetValue('cmi.learner_name') };
    },
    load: function () { return this.api.GetValue('cmi.suspend_data'); },
    save: function (data, progress) {
      this.api.SetValue('cmi.suspend_data', data);
      if (progress != null) this.api.SetValue('cmi.progress_measure', String(progress));
      this.api.Commit('');
    },
    interaction: function (q, result, isoTime) {
      var p = 'cmi.interactions.' + this.n + '.';
      var r = result.response;
      this.api.SetValue(p + 'id', 'urn:hp:question:' + q.id);
      this.api.SetValue(p + 'type', interactionType(q));
      this.api.SetValue(p + 'description', String(q.prompt || '').slice(0, 250));
      this.api.SetValue(p + 'learner_response', Array.isArray(r) ? r.join('[,]') : String(r).slice(0, 250));
      this.api.SetValue(p + 'result', result.correct === null ? 'neutral' : result.correct ? 'correct' : 'incorrect');
      this.api.SetValue(p + 'timestamp', isoTime.slice(0, 19) + 'Z');
      this.n += 1;
      this.api.Commit('');
    },
    finish: function (score, passed, seconds) {
      var api = this.api;
      if (score.max) {
        api.SetValue('cmi.score.min', '0');
        api.SetValue('cmi.score.max', String(score.max));
        api.SetValue('cmi.score.raw', String(score.raw));
        api.SetValue('cmi.score.scaled', String(score.scaled));
      }
      api.SetValue('cmi.progress_measure', '1');
      api.SetValue('cmi.completion_status', 'completed');
      if (passed !== null) api.SetValue('cmi.success_status', passed ? 'passed' : 'failed');
      api.SetValue('cmi.exit', 'normal');
      api.SetValue('cmi.session_time', isoDuration(seconds));
      api.Commit('');
      return Promise.resolve();
    },
    leave: function (seconds, finished) {
      if (this.terminated) return;
      this.terminated = true;
      try {
        // A finished attempt keeps exit=normal (set in finish); only an
        // unfinished one is suspended for resuming.
        if (!finished) {
          this.api.SetValue('cmi.exit', 'suspend');
          this.api.SetValue('cmi.session_time', isoDuration(seconds));
        }
        this.api.Commit('');
        this.api.Terminate('');
      } catch (e) { /* the LMS may already be gone */ }
    },
  };

  function Scorm12(api) {
    this.api = api;
    this.kind = 'scorm12';
    this.stateLimit = 4096;
    this.n = 0;
  }
  Scorm12.prototype = {
    start: function () {
      this.api.LMSInitialize('');
      this.n = parseInt(this.api.LMSGetValue('cmi.interactions._count'), 10) || 0;
      if (this.api.LMSGetValue('cmi.core.lesson_status') === 'not attempted') {
        this.api.LMSSetValue('cmi.core.lesson_status', 'incomplete');
      }
      return Promise.resolve();
    },
    learner: function () {
      return { id: this.api.LMSGetValue('cmi.core.student_id'), name: this.api.LMSGetValue('cmi.core.student_name') };
    },
    load: function () { return this.api.LMSGetValue('cmi.suspend_data'); },
    save: function (data) {
      // packState already fits stateLimit; never cut JSON here.
      this.api.LMSSetValue('cmi.suspend_data', data);
      this.api.LMSCommit('');
    },
    interaction: function (q, result) {
      var p = 'cmi.interactions.' + this.n + '.';
      var r = result.response;
      // SCORM 1.2 choice responses are single characters: map option ids to
      // a, b, c… by their position.
      var letters = function (v) {
        var i = (q.choices || []).map(function (c) { return String(c.id); }).indexOf(String(v));
        return i >= 0 && i < 26 ? String.fromCharCode(97 + i) : '';
      };
      var response = Array.isArray(r) ? r.map(letters).join(',') : q.question_type === 'true_false'
        ? (norm(r) === 'true' ? 't' : 'f')
        : q.question_type === 'single_choice' ? letters(r) : String(r).slice(0, 255);
      var now = new Date();
      this.api.LMSSetValue(p + 'id', scorm12Id('q_' + q.id));
      this.api.LMSSetValue(p + 'type', interactionType(q));
      this.api.LMSSetValue(p + 'student_response', response);
      this.api.LMSSetValue(p + 'result', result.correct === null ? 'neutral' : result.correct ? 'correct' : 'wrong');
      this.api.LMSSetValue(p + 'time', now.toTimeString().slice(0, 8));
      this.n += 1;
      this.api.LMSCommit('');
    },
    finish: function (score, passed, seconds) {
      var api = this.api;
      if (score.max) {
        // 1.2 LMSs expect a 0-100 raw score.
        api.LMSSetValue('cmi.core.score.min', '0');
        api.LMSSetValue('cmi.core.score.max', '100');
        api.LMSSetValue('cmi.core.score.raw', String(Math.round((score.scaled || 0) * 100)));
      }
      api.LMSSetValue('cmi.core.lesson_status', passed === null ? 'completed' : passed ? 'passed' : 'failed');
      api.LMSSetValue('cmi.core.exit', '');
      api.LMSSetValue('cmi.core.session_time', scorm12Time(seconds));
      api.LMSCommit('');
      return Promise.resolve();
    },
    leave: function (seconds, finished) {
      if (this.terminated) return;
      this.terminated = true;
      try {
        if (!finished) {
          this.api.LMSSetValue('cmi.core.exit', 'suspend');
          this.api.LMSSetValue('cmi.core.session_time', scorm12Time(seconds));
        }
        this.api.LMSCommit('');
        this.api.LMSFinish('');
      } catch (e) { /* ignore */ }
    },
  };

  /** cmi5: statements to the LMS's own LRS with the fetched auth token. */
  function Cmi5(params) {
    this.kind = 'cmi5';
    this.endpoint = params.endpoint.replace(/\/?$/, '/');
    this.fetchUrl = params.fetch;
    this.actor = JSON.parse(params.actor);
    this.registration = params.registration;
    this.activityId = params.activityId;
    this.token = null;
    this.launch = {};
    this.stateLimit = 64000;
    this.state = '';
  }
  Cmi5.prototype = {
    _headers: function () {
      return { 'Content-Type': 'application/json', 'X-Experience-API-Version': '1.0.3',
        Authorization: 'Basic ' + this.token };
    },
    _context: function (extra) {
      var ctx = JSON.parse(JSON.stringify(this.launch.contextTemplate || {}));
      ctx.registration = this.registration;
      ctx.contextActivities = ctx.contextActivities || {};
      var cats = ctx.contextActivities.category || [];
      if (extra && extra.cmi5) cats = cats.concat([{ id: 'https://w3id.org/xapi/cmi5/context/categories/cmi5' }]);
      if (extra && extra.moveOn) cats = cats.concat([{ id: 'https://w3id.org/xapi/cmi5/context/categories/moveon' }]);
      if (cats.length) ctx.contextActivities.category = cats;
      return ctx;
    },
    _send: function (verb, result, extra) {
      var statement = {
        id: uuid(), actor: this.actor, verb: { id: verb }, object: { id: this.activityId, objectType: 'Activity' },
        context: this._context(extra), timestamp: new Date().toISOString(),
      };
      if (result) statement.result = result;
      return fetch(this.endpoint + 'statements', { method: 'POST', headers: this._headers(),
        body: JSON.stringify(statement), keepalive: true });
    },
    _stateUrl: function (stateId) {
      return this.endpoint + 'activities/state?stateId=' + encodeURIComponent(stateId)
        + '&activityId=' + encodeURIComponent(this.activityId)
        + '&agent=' + encodeURIComponent(JSON.stringify(this.actor))
        + '&registration=' + encodeURIComponent(this.registration);
    },
    start: function () {
      var self = this;
      var cacheKey = 'hp:cmi5token:' + this.registration;
      var cached = null;
      try { cached = global.sessionStorage.getItem(cacheKey); } catch (e) { /* ignore */ }
      // The fetch URL is single-use: a reload reuses this session's token.
      var tokenReady = cached ? Promise.resolve(cached) : fetch(this.fetchUrl, { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function (j) {
          try { global.sessionStorage.setItem(cacheKey, j['auth-token']); } catch (e) { /* ignore */ }
          return j['auth-token'];
        });
      return tokenReady
        .then(function (token) { self.token = token; })
        .then(function () { return fetch(self._stateUrl('LMS.LaunchData'), { headers: self._headers() }); })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (launch) {
          self.launch = launch || {};
          // Progress lives in the LMS's LRS, so it follows the learner.
          return fetch(self._stateUrl('hp-state'), { headers: self._headers() })
            .then(function (r) { return r.ok ? r.text() : ''; })
            .catch(function () { return ''; });
        })
        .then(function (state) {
          self.state = state || '';
          if (cached) return null;  // initialized was sent at first launch
          return self._send('http://adlnet.gov/expapi/verbs/initialized', null, { cmi5: true });
        });
    },
    /** Browse/Review launches must not record completion or success. */
    _normal: function () { return !this.launch.launchMode || this.launch.launchMode === 'Normal'; },
    learner: function () {
      var account = this.actor.account || {};
      return { id: account.name || this.actor.mbox || '', name: this.actor.name || '' };
    },
    load: function () { return this.state; },
    save: function (data) {
      this.state = data;
      fetch(this._stateUrl('hp-state'), { method: 'PUT', headers: this._headers(), body: data, keepalive: true })
        .catch(function () { /* next save retries */ });
    },
    interaction: function () { /* answers go to the platform LRS (study mode) only */ },
    finish: function (score, passed, seconds) {
      var self = this;
      if (!this._normal()) {
        return this._send('http://adlnet.gov/expapi/verbs/terminated', { duration: isoDuration(seconds) }, { cmi5: true })
          .then(function () { self.terminated = true; });
      }
      var moveOn = this.launch.moveOn || 'Completed';
      var mastery = this.launch.masteryScore;
      if (mastery != null && score.scaled != null) passed = score.scaled >= mastery;
      var duration = isoDuration(seconds);
      var chain = this._send('http://adlnet.gov/expapi/verbs/completed', { completion: true, duration: duration },
        { cmi5: true, moveOn: /Completed/.test(moveOn) });
      if (passed !== null) {
        chain = chain.then(function () {
          var result = { success: passed, duration: duration };
          if (score.scaled != null) result.score = { scaled: score.scaled, raw: score.raw, min: 0, max: score.max };
          return self._send(passed ? 'http://adlnet.gov/expapi/verbs/passed' : 'http://adlnet.gov/expapi/verbs/failed',
            result, { cmi5: true, moveOn: /Passed/.test(moveOn) });
        });
      }
      return chain.then(function () {
        return self._send('http://adlnet.gov/expapi/verbs/terminated', { duration: duration }, { cmi5: true });
      }).then(function () { self.terminated = true; });
    },
    leave: function (seconds) {
      if (!this.terminated) {
        this.terminated = true;
        this._send('http://adlnet.gov/expapi/verbs/terminated', { duration: isoDuration(seconds) }, { cmi5: true });
      }
    },
  };

  /** Opened outside an LMS: progress in localStorage, nothing reported. */
  function Standalone(unitId) {
    this.kind = 'standalone';
    this.stateLimit = 64000;
    this.key = 'hp:unit:' + unitId;
  }
  Standalone.prototype = {
    start: function () { return Promise.resolve(); },
    learner: function () { return { id: '', name: '' }; },
    load: function () { try { return global.localStorage.getItem(this.key) || ''; } catch (e) { return ''; } },
    save: function (data) { try { global.localStorage.setItem(this.key, data); } catch (e) { /* ignore */ } },
    interaction: function () {},
    finish: function () { return Promise.resolve(); },
    leave: function () {},
  };

  function detectAdapter(win, unitId) {
    var params = {};
    try {
      new URLSearchParams(win.location.search).forEach(function (v, k) { params[k] = v; });
    } catch (e) { /* ignore */ }
    if (params.endpoint && params.fetch && params.actor && params.registration && params.activityId) {
      return new Cmi5(params);
    }
    var api2004 = findApi(win, 'API_1484_11');
    if (api2004) return new Scorm2004(api2004);
    var api12 = findApi(win, 'API');
    if (api12) return new Scorm12(api12);
    return new Standalone(unitId);
  }

  // ---------------------------------------------------------------------------
  // Platform LRS (study mode only, after consent)
  // ---------------------------------------------------------------------------

  function StudyReporter(config, unit, adapter) {
    this.lrs = config.lrs;
    this.study = config.study;
    this.unit = unit;
    this.adapter = adapter;
    this.queueKey = 'hp:outbox:' + unit.id;
  }
  StudyReporter.prototype = {
    /** The LMS learner, identified within THIS package (credential key):
     *  stable whatever page/referrer the LMS launches from. null when the
     *  LMS gives no learner id — then nothing is reported at all. */
    actor: function () {
      if (this.adapter.kind === 'cmi5') return this.adapter.actor;
      var learner = this.adapter.learner();
      if (!learner || !learner.id) return null;
      return { objectType: 'Agent', account: { homePage: 'urn:hp:package:' + this.lrs.key, name: String(learner.id) } };
    },
    canReport: function () { return !!this.actor(); },
    _auth: function () {
      return 'Basic ' + global.btoa(this.lrs.key + ':' + this.lrs.secret);
    },
    _headers: function () {
      var h = { 'Content-Type': 'application/json', 'X-Experience-API-Version': '1.0.3', Authorization: this._auth() };
      if (this.token) h['X-HP-Participant-Token'] = this.token;
      return h;
    },
    _post: function (path, body) {
      return fetch(this.lrs.endpoint.replace(/\/$/, '') + path, {
        method: 'POST', keepalive: true, headers: this._headers(), body: JSON.stringify(body),
      });
    },
    /** Resolves to {ok, token?, code?}: the participant token proves later
     *  reports/withdrawals come from this learner's session. */
    consent: function (accepted) {
      var body = { actor: this.actor(), version: this.study.consent_version, adult_confirmed: true,
        revoke: !accepted };
      if (this.token) body.participant_token = this.token;
      return this._post('/consent', body).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          return { ok: r.ok, status: r.status, token: j.participant_token, code: j.code };
        });
      });
    },
    statement: function (verb, objectKind, objectId, name, result, registration) {
      var base = this.lrs.iri_base;
      var st = {
        id: uuid(), actor: this.actor(), timestamp: new Date().toISOString(),
        verb: { id: this.lrs.verbs[verb] },
        object: { objectType: 'Activity', id: base + '/activities/' + objectKind + '/' + objectId,
          definition: { type: (this.lrs.activity_types || {})[objectKind] || base + '/activities/' + objectKind,
            name: name ? { es: name } : undefined } },
        context: { registration: registration, extensions: {} },
      };
      st.context.extensions[base + '/extensions/study'] = this.study.id;
      if (this.unit.city) st.context.extensions[base + '/extensions/city'] = this.unit.city;
      st.context.extensions[base + '/extensions/unit'] = this.unit.id;
      if (result) st.result = result;
      this.enqueue(st);
    },
    enqueue: function (st) {
      var q = this._read();
      q.push(st);
      this._write(q.slice(-500));
      this.flush();
    },
    flush: function () {
      var self = this;
      var q = this._read();
      if (!this.token) return Promise.resolve();  // nothing leaves before consent is confirmed
      if (!q.length || this.flushing || (global.navigator && global.navigator.onLine === false)) return Promise.resolve();
      this.flushing = true;
      var batch = q.slice(0, 50);
      return fetch(this.lrs.endpoint.replace(/\/$/, '') + '/statements', {
        method: 'POST', keepalive: true, headers: this._headers(),
        body: JSON.stringify(batch),
      }).then(function (r) {
        if (r.ok || r.status === 400) { // 400: malformed — don't retry it forever
          self._write(self._read().slice(batch.length));
          return true;
        }
        return false;
      }).catch(function () { return false; /* stay queued until online/next event */ }).then(function (sent) {
        self.flushing = false;
        // Statements queued while this batch was in flight go out now.
        if (sent && self._read().length) return self.flush();
      });
    },
    clear: function () { this._write([]); },
    _read: function () { try { return JSON.parse(global.localStorage.getItem(this.queueKey) || '[]'); } catch (e) { return []; } },
    _write: function (q) { try { global.localStorage.setItem(this.queueKey, JSON.stringify(q)); } catch (e) { /* ignore */ } },
  };

  // ---------------------------------------------------------------------------
  // UI
  // ---------------------------------------------------------------------------

  function el(tag, attrs, children) {
    var node = global.document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'html') node.innerHTML = attrs[k]; // server-sanitized instructions only
      else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), attrs[k]);
      else node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }

  function Player(root, unit, config, adapter) {
    this.root = root;
    this.unit = unit;
    this.config = config || {};
    this.adapter = adapter;
    this.t = TEXT[unit.language] || TEXT.es;
    this.started = Date.now();
    this.state = { index: 0, answers: {}, consent: null, registration: null, done: false };
    var reporter = this.config.study && this.config.lrs ? new StudyReporter(this.config, unit, adapter) : null;
    this.reporter = reporter && reporter.canReport() ? reporter : null;
  }

  Player.prototype = {
    run: function () {
      var self = this;
      return this.adapter.start().catch(function () { /* still usable without the LMS */ }).then(function () {
        // The reporter may only be decidable now (cmi5 actor after launch).
        if (self.reporter && !self.reporter.canReport()) self.reporter = null;
        var saved = unpackState(self.adapter.load() || '', self.unit);
        if (saved) self.state = saved;
        if (!self.state.registration) self.state.registration = self.adapter.registration || uuid();
        if (self.reporter) self.reporter.token = self.state.token || null;
        var leave = function () { self.adapter.leave(self.elapsed(), self.state.done); };
        global.addEventListener('pagehide', leave);  // iOS Safari never fires beforeunload
        global.addEventListener('beforeunload', leave);
        global.addEventListener('online', function () {
          if (!self.reporter) return;
          if (self.state.consent === 'pending') self.sendConsent();
          else self.reporter.flush();
        });
        if (self.reporter && self.state.consent === 'pending') self.sendConsent();
        if (self.reporter && !self.state.consent) return self.renderConsent();
        self.track('attempted', 'unit', self.unit.id, self.unit.title);
        return self.render();
      });
    },
    elapsed: function () { return (Date.now() - this.started) / 1000; },
    persist: function () {
      var total = this.unit.activities.length;
      this.adapter.save(packState(this.state, this.unit, this.adapter.stateLimit),
        total ? Math.min(1, this.state.index / total) : null);
    },
    track: function (verb, kind, id, name, result) {
      // Queued from consent on; sent only once the platform confirmed it.
      if (this.reporter && (this.state.consent === 'accepted' || this.state.consent === 'pending')) {
        this.reporter.statement(verb, kind, id, name, result, this.state.registration);
      }
    },

    renderConsent: function () {
      var self = this, t = this.t, study = this.config.study;
      var read = el('input', { type: 'checkbox', id: 'hp-read' });
      var adult = el('input', { type: 'checkbox', id: 'hp-adult' });
      var accept = el('button', { type: 'button', class: 'hp-btn hp-primary', text: t.accept, disabled: 'disabled',
        onclick: function () { self.decide('accepted'); } });
      function sync() { if (read.checked && adult.checked) accept.removeAttribute('disabled'); else accept.setAttribute('disabled', 'disabled'); }
      read.addEventListener('change', sync);
      adult.addEventListener('change', sync);
      var uses = el('ul', {}, (study.data_uses || []).map(function (u) { return el('li', { text: u }); }));
      this.mount(el('section', { class: 'hp-card hp-consent', role: 'dialog', 'aria-labelledby': 'hp-consent-title' }, [
        el('h1', { id: 'hp-consent-title', text: study.consent_title || t.consentTitle }),
        el('p', { class: 'hp-muted', text: study.title }),
        el('div', { class: 'hp-consent-body', text: study.consent_body }),
        uses,
        el('p', { class: 'hp-muted', text: t.consentNote }),
        el('label', { class: 'hp-check', for: 'hp-read' }, [read, el('span', { text: t.consentRead })]),
        el('label', { class: 'hp-check', for: 'hp-adult' }, [adult, el('span', { text: t.consentAdult })]),
        el('div', { class: 'hp-actions' }, [
          el('button', { type: 'button', class: 'hp-btn', text: t.decline, onclick: function () { self.decide('declined'); } }),
          accept,
        ]),
      ]));
    },
    decide: function (decision) {
      if (decision === 'accepted' && this.reporter) {
        this.state.consent = 'pending';
        this.persist();
        this.track('attempted', 'unit', this.unit.id, this.unit.title);
        this.sendConsent();
      } else {
        this.state.consent = 'declined';
        this.persist();
      }
      this.render();
    },
    /** Retried on load/online until the platform answers. */
    sendConsent: function () {
      var self = this;
      return this.reporter.consent(true).then(function (r) {
        if (r.ok && r.token) {
          self.state.consent = 'accepted';
          self.state.token = r.token;
          self.reporter.token = r.token;
          self.persist();
          return self.reporter.flush();
        }
        if (r.status === 409) {
          // Outdated package text, or this learner already takes part from
          // another session: report nothing from here.
          self.state.consent = 'declined';
          self.notice = r.code === 'consent_version_outdated' ? self.t.consentOutdated : self.t.alreadyParticipating;
          self.reporter.clear();
          self.persist();
        }
      }).catch(function () { /* stays pending; retried */ });
    },
    withdraw: function () {
      if (this.reporter && this.state.token) this.reporter.consent(false);
      if (this.reporter) this.reporter.clear();
      this.state.consent = 'declined';
      this.state.token = null;
      this.persist();
      this.render();
    },

    mount: function (node) {
      this.root.innerHTML = '';
      this.root.appendChild(node);
      var heading = node.querySelector('h1, h2');
      if (heading) { heading.setAttribute('tabindex', '-1'); heading.focus(); }
    },

    renderVisualization: function (v) {
      // The data travels as a table (works offline, readable by screen
      // readers); bars are a visual aid drawn from the same numbers.
      var t = this.t, parts = [el('h3', { text: v.title })];
      if (v.description) parts.push(el('p', { text: v.description }));
      if (v.unavailable) {
        parts.push(el('p', { class: 'hp-muted', text: t.vizUnavailable }));
      } else if (v.rows && v.rows.length) {
        var max = 0;
        v.rows.forEach(function (r) { var n = Number(r[r.length - 1]); if (n > max) max = n; });
        var head = el('tr', {}, (v.columns || []).map(function (c) { return el('th', { scope: 'col', text: String(c) }); }));
        var rows = v.rows.map(function (r) {
          var value = Number(r[r.length - 1]);
          var cells = r.slice(0, -1).map(function (c) { return el('td', { text: String(c) }); });
          var bar = el('span', { class: 'hp-bar', 'aria-hidden': 'true' });
          bar.style.width = (max > 0 ? Math.round(100 * value / max) : 0) + '%';
          cells.push(el('td', { class: 'hp-num' }, [el('span', { text: String(r[r.length - 1]) }), bar]));
          return el('tr', {}, cells);
        });
        parts.push(el('table', { class: 'hp-viz' }, [el('thead', {}, [head]), el('tbody', {}, rows)]));
      } else if (v.count != null) {
        parts.push(el('p', { text: t.vizCount.replace('{n}', v.count) }));
      }
      (v.notes || []).forEach(function (n) { parts.push(el('p', { class: 'hp-muted', text: n })); });
      if (v.platform_url) {
        parts.push(el('p', {}, [el('a', { href: v.platform_url, target: '_blank', rel: 'noopener', text: t.vizOpen })]));
      }
      return el('figure', { class: 'hp-viz-figure' }, parts);
    },

    render: function () {
      var self = this, t = this.t, acts = this.unit.activities, total = acts.length;
      if (this.state.done || this.state.index >= total) return this.renderSummary();
      var a = acts[this.state.index];
      var body = [
        el('p', { class: 'hp-progress', text: t.progress.replace('{n}', this.state.index + 1).replace('{total}', total) }),
        el('progress', { max: String(total), value: String(this.state.index + 1), 'aria-hidden': 'true' }),
        el('h2', { text: a.title }),
      ];
      if (a.duration_minutes) body.push(el('p', { class: 'hp-muted', text: a.duration_minutes + ' ' + t.minutes }));
      if (a.kind === 'field_task') body.push(el('p', { class: 'hp-tag', text: t.fieldTask }));
      if (a.kind === 'discussion') body.push(el('p', { class: 'hp-tag', text: t.discussion }));
      if (a.instructions) body.push(el('div', { class: 'hp-instructions', html: a.instructions }));
      if (a.content) body.push(this.renderContent(a.content));
      if (a.visualization) body.push(this.renderVisualization(a.visualization));
      if (a.platform_url) {
        body.push(el('p', {}, [el('a', { href: a.platform_url, target: '_blank', rel: 'noopener', text: t.openOnPlatform })]));
      }
      (a.questions || []).forEach(function (q) { body.push(self.renderQuestion(q)); });
      body.push(el('div', { class: 'hp-actions' }, [
        this.state.index > 0 ? el('button', { type: 'button', class: 'hp-btn', text: t.prev,
          onclick: function () { self.go(-1); } }) : null,
        el('button', { type: 'button', class: 'hp-btn hp-primary', text: this.state.index === total - 1 ? t.finish : t.next,
          onclick: function () { self.go(1); } }),
      ]));
      this.mount(el('article', { class: 'hp-card' }, body));
    },

    renderContent: function (content) {
      var parts = [];
      if (content.image) parts.push(el('img', { src: content.image, alt: content.image_alt || content.title || '' }));
      if (content.title) parts.push(el('h3', { text: content.title }));
      if (content.description) parts.push(el('p', { class: 'hp-pre', text: content.description }));
      return el('figure', { class: 'hp-content' }, parts);
    },

    renderQuestion: function (q) {
      var self = this, t = this.t, name = 'q-' + q.id;
      var saved = this.state.answers[q.id];
      var feedback = el('p', { class: 'hp-feedback', role: 'status', 'aria-live': 'polite' });
      var inputs = [];
      var field;
      if (q.question_type === 'short_answer') {
        field = el('textarea', { id: name, rows: '3', placeholder: t.answerPlaceholder });
        if (saved) field.value = saved.response;
        inputs.push(field);
      } else {
        var options = q.question_type === 'true_false'
          ? [{ id: 'true', text: t.trueLabel }, { id: 'false', text: t.falseLabel }]
          : (q.choices || []);
        var type = q.question_type === 'multiple_choice' ? 'checkbox' : 'radio';
        options.forEach(function (c, i) {
          var id = name + '-' + i;
          var input = el('input', { type: type, name: name, id: id, value: String(c.id) });
          if (saved && (Array.isArray(saved.response) ? saved.response.indexOf(String(c.id)) >= 0 : saved.response === String(c.id))) {
            input.checked = true;
          }
          inputs.push(el('label', { class: 'hp-option', for: id }, [input, el('span', { text: c.text })]));
        });
      }
      function show(result) {
        feedback.textContent = result.correct === null ? t.pending : result.correct ? t.correct : t.incorrect;
        feedback.className = 'hp-feedback ' + (result.correct === null ? 'hp-pending' : result.correct ? 'hp-ok' : 'hp-ko');
        if (q.feedback && result.correct !== null) feedback.textContent += ' ' + q.feedback;
      }
      var check;
      function lock() {
        // Graded package: one answer per question (no trying every option).
        Array.prototype.forEach.call(fieldset.querySelectorAll('input, textarea'), function (i) { i.disabled = true; });
        check.disabled = true;
      }
      check = el('button', { type: 'button', class: 'hp-btn', text: t.check, onclick: function () {
        var response;
        if (q.question_type === 'short_answer') response = field.value;
        else if (q.question_type === 'multiple_choice') {
          response = Array.prototype.slice.call(self.root.querySelectorAll('input[name="' + name + '"]:checked'))
            .map(function (i) { return i.value; });
        } else {
          var chosen = self.root.querySelector('input[name="' + name + '"]:checked');
          if (!chosen) return;
          response = chosen.value;
        }
        if (self.state.answers[q.id]) return;
        var result = grade(q, response);
        self.answer(q, result);
        show(result);
        lock();
      } });
      var fieldset = el('fieldset', { class: 'hp-question' }, [el('legend', { text: q.prompt })].concat(inputs).concat([check, feedback]));
      if (saved) { show(saved); lock(); }
      return fieldset;
    },

    answer: function (q, result) {
      this.state.answers[q.id] = result;
      this.adapter.interaction(q, result, new Date().toISOString());
      var xresult = { response: Array.isArray(result.response) ? result.response.join('[,]') : String(result.response) };
      if (result.correct !== null) xresult.success = result.correct;
      this.track('answered', 'question', q.id, q.prompt.slice(0, 80), xresult);
      this.persist();
    },

    go: function (delta) {
      var acts = this.unit.activities;
      if (delta > 0) this.track('experienced', 'unit-activity', acts[this.state.index].id, acts[this.state.index].title);
      this.state.index = Math.max(0, this.state.index + delta);
      if (this.state.index >= acts.length) return this.complete();
      this.persist();
      this.render();
    },

    complete: function () {
      var self = this;
      var score = scoreOf(this.unit, this.state.answers);
      // Success only when something was actually graded; a reading-only unit
      // is "completed", never "passed" by default.
      var mastery = this.config.mastery_score;
      var passed = score.max && mastery != null ? score.scaled >= mastery : null;
      this.state.done = true;
      this.persist();
      var result = { completion: true, duration: isoDuration(this.elapsed()) };
      if (score.max) result.score = { raw: score.raw, max: score.max, min: 0, scaled: score.scaled };
      if (passed !== null) result.success = passed;
      this.track('completed', 'unit', this.unit.id, this.unit.title, result);
      return this.adapter.finish(score, passed, this.elapsed()).catch(function () {}).then(function () {
        self.renderSummary();
      });
    },

    renderSummary: function () {
      var self = this, t = this.t;
      var score = scoreOf(this.unit, this.state.answers);
      var parts = [el('h2', { text: t.done })];
      if (score.max) parts.push(el('p', { class: 'hp-score', text: t.score.replace('{raw}', score.raw).replace('{max}', score.max) }));
      if (this.unit.license_label) parts.push(el('p', { class: 'hp-muted', text: t.licence + ': ' + this.unit.license_label }));
      if (this.notice) parts.push(el('p', { class: 'hp-muted', text: this.notice }));
      if (this.reporter && this.state.consent === 'pending') parts.push(el('p', { class: 'hp-muted', text: t.consentPending }));
      if (this.reporter && this.state.consent === 'accepted') {
        parts.push(el('button', { type: 'button', class: 'hp-link', text: t.withdraw, onclick: function () { self.withdraw(); } }));
      } else if (this.reporter && this.state.consent === 'declined') {
        parts.push(el('p', { class: 'hp-muted', text: t.withdrawn }));
      }
      this.mount(el('section', { class: 'hp-card' }, parts));
    },
  };

  function boot() {
    var root = global.document.getElementById('hp-app');
    if (!root || !global.HP_UNIT) return;
    var adapter = detectAdapter(global, global.HP_UNIT.id);
    var player = new Player(root, global.HP_UNIT, global.HP_CONFIG || {}, adapter);
    global.HPPlayerInstance = player;
    player.run();
  }

  global.HPPlayer = {
    grade: grade, scoreOf: scoreOf, packState: packState, unpackState: unpackState, isoDuration: isoDuration,
    scorm12Time: scorm12Time, scorm12Id: scorm12Id, detectAdapter: detectAdapter, Player: Player,
    Scorm12: Scorm12, Scorm2004: Scorm2004, Cmi5: Cmi5, Standalone: Standalone, StudyReporter: StudyReporter,
    boot: boot,
  };

  if (global.document && !global.HP_NO_AUTOBOOT) {
    if (global.document.readyState === 'loading') global.document.addEventListener('DOMContentLoaded', boot);
    else boot();
  }
})(typeof window !== 'undefined' ? window : this);
