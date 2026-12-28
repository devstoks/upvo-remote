/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Keeps the console's pages current by changing only what changed, so nothing flickers. */
(function () {
  var people = document.getElementById('people'), invite = document.getElementById('invite'), last = null;
  function put(place, html) {
    var focus = document.activeElement, form = focus && place.contains(focus) && focus.form ? focus.form.getAttribute('action') : null;
    place.innerHTML = html;
    var forms = place.querySelectorAll('form'), wanted = place.querySelector('[autofocus]');
    for (var i = 0; i < forms.length; i++) if (forms[i].getAttribute('action') === form) wanted = forms[i].querySelector('button');
    if (wanted) wanted.focus();
  }
  function show(text) {
    if (text === last) return;
    var now = text.split('\u001e'), before = (last || '\u001e').split('\u001e');
    if (!people) { if (now[2] === '1') location.replace('/friends'); last = text; return; }
    if (last === null) { last = text; if (people.innerHTML.replace(/['"]/g, '') === now[0].replace(/['"]/g, '')) return; }
    if (now[0] !== before[0]) put(people, now[0]);
    if (now[1] !== before[1]) put(invite, now[1]);
    last = text;
  }
  function ask(method, address) {
    var request = new XMLHttpRequest();
    request.open(method, address, true);
    request.timeout = 5000;
    request.onload = function () { if (request.status === 200) show(request.responseText); };
    request.send();
  }
  /* A button answers in place, without opening the page again. */
  if (people) document.addEventListener('submit', function (event) {
    var action = event.target.getAttribute('action');
    if (action.indexOf('/friends/') !== 0) return;
    event.preventDefault();
    ask('POST', '/friends-live' + action.slice(8));
  });
  setInterval(function () { ask('GET', '/friends-live'); }, 1500);
}());
