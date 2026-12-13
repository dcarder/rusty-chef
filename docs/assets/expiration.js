/* ================================================================
   EXPIRATION TRACKER
   Scan a grocery receipt, get a use-by date for each item, fix any
   date, and get warned the day before something goes bad.
   Uses the same list as My Kitchen (localStorage "rc_kitchen",
   items { k: key, d: use-by date, q: how many }), so both pages
   and the Pantry Tool stay in sync.
   Needs: recipes-data.js (RC_PANTRY), receipt.js (RC_RECEIPT),
   kitchen.js (RC_SHELF).
   ================================================================ */
(function () {
  "use strict";

  function load(k, f) { try { var v = JSON.parse(localStorage.getItem(k)); return v == null ? f : v; } catch (e) { return f; } }
  function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pad(n) { return ("0" + n).slice(-2); }
  function iso(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function today() { var d = new Date(); d.setHours(0, 0, 0, 0); return d; }
  function parse(s) { var p = s.split("-"); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function plusDays(n) { var d = today(); d.setDate(d.getDate() + n); return iso(d); }
  function daysLeft(s) { return s ? Math.round((parse(s) - today()) / 86400000) : null; }
  function niceDate(s) { return parse(s).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }); }
  function list(names) {
    return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }

  window.RC_EXPIRY_init = function () {
    var root = document.getElementById("expiry");
    if (!root || !window.RC_PANTRY || !window.RC_RECEIPT) return;
    var SHELF = window.RC_SHELF || {};
    var labels = {}, groups = {}, order = [];
    window.RC_PANTRY.forEach(function (p) { labels[p.k] = p.l; if (!groups[p.g]) { groups[p.g] = []; order.push(p.g); } groups[p.g].push(p); });

    var items = load("rc_kitchen", []).filter(function (it) { return it && labels[it.k]; });
    items.forEach(function (it) { it.q = Math.max(1, Math.min(99, parseInt(it.q, 10) || 1)); });
    function store() { save("rc_kitchen", items); }
    function syncPantry(k, add) {
      var have = load("rc_pantry", []), i = have.indexOf(k);
      if (add && i === -1) have.push(k);
      if (!add && i !== -1) have.splice(i, 1);
      save("rc_pantry", have);
    }
    function defaultDate(k) { var n = SHELF[k]; return n ? plusDays(n) : ""; }
    function putItem(k, d, q) {
      var old = items.filter(function (it) { return it.k === k; })[0];
      if (old) { old.q = Math.min(99, old.q + q); if (d && (!old.d || d < old.d)) old.d = d; }
      else items.push({ k: k, d: d || null, q: q });
      syncPantry(k, true);
    }

    var warnEl = document.getElementById("x-warn"), listEl = document.getElementById("x-list");
    var scanEl = document.getElementById("x-scan"), calBox = document.getElementById("x-calbox");
    var selEl = document.getElementById("x-item"), dateEl = document.getElementById("x-date");
    var addedEl = document.getElementById("x-added");

    // ---- phone alarms: a calendar event at 9am the day before, with an alert ----
    // No server needed: the phone's own calendar makes it go off.
    var UA = navigator.userAgent || "";
    var isIOS = /iPhone|iPad|iPod/.test(UA) || (/Macintosh/.test(UA) && "ontouchend" in document);
    var isAndroid = /Android/.test(UA);
    var inApp = /FBAN|FBAV|Instagram|Line\/|Snapchat|TikTok|Twitter/i.test(UA);
    var alarms = load("rc_alarms", {}); // "key|date" -> 1 once an alarm was added for that date
    function akey(it) { return it.k + "|" + it.d; }
    (function prune() {
      var keep = {}; items.forEach(function (it) { if (alarms[akey(it)]) keep[akey(it)] = 1; });
      alarms = keep; save("rc_alarms", alarms);
    })();
    function needsAlarm(it) { var n = daysLeft(it.d); return n !== null && n >= 1; }
    // 9am the day before. If that time has already passed (it expires tomorrow), go off in 15 minutes instead.
    function alarmAt(it) {
      var d = parse(it.d); d.setDate(d.getDate() - 1); d.setHours(9, 0, 0, 0);
      var soon = new Date(Date.now() + 15 * 60000); soon.setSeconds(0, 0);
      return d < soon ? soon : d;
    }
    function stamp(d) { return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + "T" + pad(d.getHours()) + pad(d.getMinutes()) + "00"; }
    function endOf(d) { return new Date(d.getTime() + 15 * 60000); }
    function aTitle(it) { return labels[it.k] + " expires tomorrow (The Rusty Chef)"; }
    function aDetails(it) { return "Your " + labels[it.k].toLowerCase() + " is good until " + niceDate(it.d) + ". Ideas for using it up: https://therustychef.com/kitchen.html"; }
    function escI(s) { return s.replace(/\\/g, "\\\\").replace(/([,;])/g, "\\$1"); }
    function icsFor(list) {
      var now = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+/, ""), ev = [];
      list.forEach(function (it) {
        var d = alarmAt(it);
        ev.push("BEGIN:VEVENT", "UID:" + it.k + "-" + it.d + "@therustychef.com", "DTSTAMP:" + now,
          "DTSTART:" + stamp(d), "DTEND:" + stamp(endOf(d)), "SUMMARY:" + escI(aTitle(it)),
          "DESCRIPTION:" + escI(aDetails(it)), "URL:https://therustychef.com/expiration.html",
          "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + escI(aTitle(it)), "TRIGGER:PT0M", "END:VALARM", "END:VEVENT");
      });
      return ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//The Rusty Chef//Expiration//EN"].concat(ev, ["END:VCALENDAR"]).join("\r\n");
    }
    function gLink(it) {
      var d = alarmAt(it);
      return "https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + encodeURIComponent(aTitle(it)) +
        "&dates=" + stamp(d) + "/" + stamp(endOf(d)) + "&details=" + encodeURIComponent(aDetails(it));
    }
    function whenText(it) {
      var d = alarmAt(it);
      return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) + " at " + d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
    }
    var IOS_STEPS = '<div class="ksteps" data-steps hidden><p><strong>Almost done! On iPhone:</strong></p><ol>' +
      '<li>Tap the <strong>&#11015; downloads arrow</strong> on the left of Safari\'s address bar (it may be inside the <strong>&#7424;A</strong> menu).</li>' +
      '<li>Tap the file <strong>rusty-chef-alarms</strong>.</li><li>Tap <strong>Add All</strong> (or <strong>Add to Calendar</strong>). Done!</li></ol>' +
      (inApp ? '<p class="muted small">Opened this from Facebook, Instagram or another app? Open the page in Safari first. Calendar files don\'t work inside those apps.</p>' : "") + "</div>";
    var OTHER_STEPS = '<div class="ksteps" data-steps hidden><p>Open the downloaded file and choose <strong>Add</strong> or <strong>Save</strong>.</p></div>';
    function alarmHTML(list, heading) {
      list = list.filter(needsAlarm);
      if (!list.length) return "";
      var keys = esc(list.map(akey).join(","));
      var apple = '<a class="btn' + (isAndroid ? " btn-ghost" : "") + '" data-alarm-all="' + keys + '" href="data:text/calendar;charset=utf-8,' +
        encodeURIComponent(icsFor(list)) + '" download="rusty-chef-alarms.ics">' +
        (isIOS ? "&#128276; Set " + (list.length > 1 ? list.length + " alarms" : "alarm") + " on my iPhone" : (isAndroid ? "Other calendar app" : "&#128276; Apple / Outlook calendar")) + "</a>";
      var g;
      if (list.length === 1) {
        g = '<a class="btn' + (isAndroid ? "" : " btn-ghost") + '" target="_blank" rel="noopener" data-alarm="' + esc(akey(list[0])) + '" href="' + esc(gLink(list[0])) + '">' +
          (isAndroid ? "&#128276; Set alarm in Google Calendar" : "Google Calendar") + "</a>";
      } else {
        g = '<details class="xg"' + (isAndroid ? " open" : "") + "><summary>" + (isAndroid ? "&#128276; Set alarms in Google Calendar (tap each one)" : "Use Google Calendar instead (tap each one)") + "</summary><ul>" +
          list.map(function (it) {
            return '<li><a target="_blank" rel="noopener" data-alarm="' + esc(akey(it)) + '" href="' + esc(gLink(it)) + '">&#128276; ' + esc(labels[it.k]) + "</a> <span class=\"muted small\">goes off " + esc(whenText(it)) + "</span></li>";
          }).join("") + "</ul></details>";
      }
      return '<div class="xalarm">' + (heading ? "<p><strong>" + heading + "</strong></p>" : "") +
        '<div class="xalarm-btns">' + (isAndroid ? g + apple : apple + g) + "</div>" + (isIOS ? IOS_STEPS : OTHER_STEPS) +
        '<p class="muted small">Your phone goes off at 9am the day before each item expires (or in 15 minutes if that time has already passed). Make sure notifications are on for your calendar app.</p></div>';
    }
    root.addEventListener("click", function (e) {
      var all = e.target.closest("[data-alarm-all]"), one = e.target.closest("[data-alarm]");
      if (!all && !one) return;
      (all ? all.getAttribute("data-alarm-all") : one.getAttribute("data-alarm")).split(",").forEach(function (k) { alarms[k] = 1; });
      save("rc_alarms", alarms);
      if (all) { var box = all.closest(".xalarm"), st = box && box.querySelector("[data-steps]"); if (st) st.hidden = false; }
      if (one) { one.classList.add("xdone"); }
    });

    // ---- warnings: what expires tomorrow, today, or already has ----
    function renderWarn() {
      var past = [], now = [], tom = [];
      items.forEach(function (it) {
        var n = daysLeft(it.d); if (n === null) return;
        var name = esc(labels[it.k].toLowerCase());
        if (n < 0) past.push(name); else if (n === 0) now.push(name); else if (n === 1) tom.push(name);
      });
      var h = "";
      if (tom.length) h += '<div class="xwarn xwarn-tom" role="alert"><strong>&#9888;&#65039; Expires tomorrow: ' + list(tom) + '.</strong> Use ' + (tom.length > 1 ? "them" : "it") + ' today or tonight, or freeze ' + (tom.length > 1 ? "them" : "it") + '. <a href="/kitchen.html#k-first">See what to cook</a></div>';
      if (now.length) h += '<div class="xwarn xwarn-bad" role="alert"><strong>Use today: ' + list(now) + '.</strong></div>';
      if (past.length) h += '<div class="xwarn xwarn-bad"><strong>Past the date: ' + list(past) + '.</strong> Check before eating, and tap "Used it" or fix the date if it\'s still good.</div>';
      if (!h && items.length) h = '<div class="xwarn xwarn-ok">&#9989; Nothing expires tomorrow. We\'ll show a warning here the day before anything does.</div>';
      warnEl.innerHTML = h;
      var missing = items.filter(function (it) { return needsAlarm(it) && !alarms[akey(it)]; });
      calBox.innerHTML = missing.length ? '<div class="xnudge">' + alarmHTML(missing,
        "&#128276; " + (missing.length === 1 ? "1 item doesn't" : missing.length + " items don't") + " have a phone alarm yet: " +
        list(missing.map(function (it) { return esc(labels[it.k].toLowerCase()); })) + ".") + "</div>" : "";
    }

    function badge(n) {
      if (n === null) return '<span class="kbadge k-ok">No date</span>';
      if (n < 0) return '<span class="kbadge k-bad">' + (n === -1 ? "Expired yesterday" : "Expired " + (-n) + " days ago") + "</span>";
      if (n === 0) return '<span class="kbadge k-bad">Expires today</span>';
      if (n === 1) return '<span class="kbadge k-bad">Expires tomorrow</span>';
      if (n <= 4) return '<span class="kbadge k-warn">' + n + " days left</span>";
      return '<span class="kbadge k-ok">' + n + " days left</span>";
    }

    function render() {
      var sorted = items.slice().sort(function (a, b) {
        var x = daysLeft(a.d), y = daysLeft(b.d);
        return (x === null ? 9999 : x) - (y === null ? 9999 : y) || labels[a.k].localeCompare(labels[b.k]);
      });
      listEl.innerHTML = sorted.length ? sorted.map(function (it) {
        var lbl = esc(labels[it.k]);
        return '<li class="krow"><div class="kname"><strong>' + lbl + "</strong>" + (it.q > 1 ? '<span class="kcount">&times;' + it.q + "</span>" : "") + badge(daysLeft(it.d)) + "</div>" +
          '<div class="kactions"><label class="kdate">Expires <input type="date" data-date="' + esc(it.k) + '" value="' + esc(it.d || "") + '" aria-label="Expiration date for ' + lbl + '"></label>' +
          (needsAlarm(it) ? '<button type="button" class="btn btn-ghost ksmall" data-panel="' + esc(it.k) + '" aria-expanded="false">' + (alarms[akey(it)] ? "&#9989; Alarm set" : "&#128276; Set alarm") + "</button>" : "") +
          '<button type="button" class="btn btn-ghost ksmall" data-used="' + esc(it.k) + '">&#10003; Used it</button></div>' +
          '<div class="kremind" id="xr-' + esc(it.k) + '" hidden></div></li>';
      }).join("") : '<li class="muted">Nothing here yet. Scan a receipt above, or add an item below.</li>';
      renderWarn();
    }

    listEl.addEventListener("change", function (e) {
      var inp = e.target.closest("[data-date]"); if (!inp) return;
      var k = inp.getAttribute("data-date");
      items.forEach(function (it) { if (it.k === k) it.d = inp.value || null; });
      store(); render();
    });
    listEl.addEventListener("click", function (e) {
      var pb = e.target.closest("[data-panel]");
      if (pb) {
        var pk = pb.getAttribute("data-panel"), pit = items.filter(function (x) { return x.k === pk; })[0], panel = document.getElementById("xr-" + pk);
        if (!pit || !panel) return;
        if (!panel.hidden) { panel.hidden = true; pb.setAttribute("aria-expanded", "false"); return; }
        panel.innerHTML = alarmHTML([pit], (alarms[akey(pit)] ? "You already set this alarm. Set it again only if you deleted it." : "Make your phone go off on " + esc(whenText(pit)) + ":"));
        panel.hidden = false; pb.setAttribute("aria-expanded", "true");
        return;
      }
      var b = e.target.closest("[data-used]"); if (!b) return;
      var k = b.getAttribute("data-used");
      items = items.filter(function (it) { return it.k !== k; });
      store(); syncPantry(k, false); render();
    });

    // ---- add by hand ----
    selEl.innerHTML = '<option value="">Pick an item&hellip;</option>' + order.map(function (g) {
      return '<optgroup label="' + esc(g) + '">' + groups[g].map(function (p) { return '<option value="' + esc(p.k) + '">' + esc(p.l) + "</option>"; }).join("") + "</optgroup>";
    }).join("");
    selEl.addEventListener("change", function () { dateEl.value = selEl.value ? defaultDate(selEl.value) : ""; });
    document.getElementById("x-add").addEventListener("click", function () {
      if (!selEl.value) { selEl.focus(); return; }
      var ak = selEl.value;
      putItem(ak, dateEl.value, 1); store(); render();
      var ait = items.filter(function (x) { return x.k === ak; })[0], ah = ait ? alarmHTML([ait], "&#9989; Added " + esc(labels[ak]) + ". Make your phone go off the day before it expires:") : "";
      addedEl.innerHTML = ah || "<p>&#9989; Added " + esc(labels[ak]) + ".</p>"; addedEl.hidden = false;
      selEl.value = ""; dateEl.value = "";
    });

    // ---- receipt scanning (read on the phone with Tesseract.js; the photo is never uploaded) ----
    var TESS = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
    function loadTess() {
      if (window.Tesseract) return Promise.resolve(window.Tesseract);
      return new Promise(function (ok, bad) {
        var s = document.createElement("script"); s.src = TESS;
        s.onload = function () { ok(window.Tesseract); }; s.onerror = bad; document.head.appendChild(s);
      });
    }
    function prepImage(file) { // grayscale, boost contrast, scale to ~1600px wide
      return new Promise(function (ok, bad) {
        var url = URL.createObjectURL(file), img = new Image();
        img.onload = function () {
          var w = img.naturalWidth, h = img.naturalHeight, sc = Math.min(2.5, Math.max(1, 1600 / w));
          if (w * sc * h * sc > 16e6) sc = Math.sqrt(16e6 / (w * h));
          var c = document.createElement("canvas"); c.width = Math.round(w * sc); c.height = Math.round(h * sc);
          var x = c.getContext("2d"); x.drawImage(img, 0, 0, c.width, c.height);
          var d = x.getImageData(0, 0, c.width, c.height), a = d.data, i, g;
          for (i = 0; i < a.length; i += 4) {
            g = 0.299 * a[i] + 0.587 * a[i + 1] + 0.114 * a[i + 2];
            g = Math.max(0, Math.min(255, (g - 128) * 1.5 + 140));
            a[i] = a[i + 1] = a[i + 2] = g;
          }
          x.putImageData(d, 0, 0); URL.revokeObjectURL(url); ok(c);
        };
        img.onerror = function () { URL.revokeObjectURL(url); bad(new Error("img")); };
        img.src = url;
      });
    }
    function scanMsg(html) { scanEl.innerHTML = html; scanEl.hidden = false; }
    function onReceipt(e) {
      var f = e.target.files && e.target.files[0]; e.target.value = "";
      if (!f) return;
      scanMsg('<p class="kscan-status">&#128269; Reading your receipt&hellip; <span id="x-pct">0%</span></p><div class="kbar"><span id="x-bar"></span></div>');
      var setPct = function (p) {
        var t = document.getElementById("x-pct"), b = document.getElementById("x-bar");
        if (t) t.textContent = Math.round(p * 100) + "%"; if (b) b.style.width = Math.round(p * 100) + "%";
      };
      var worker;
      Promise.all([loadTess(), prepImage(f)]).then(function (r) {
        return r[0].createWorker("eng", 1, {
          logger: function (m) { if (m.status === "recognizing text") setPct(m.progress); }
        }).then(function (w) {
          worker = w;
          return w.setParameters({ tessedit_pageseg_mode: "4" }).then(function () { return w.recognize(r[1]); });
        });
      }).then(function (res) {
        if (worker) worker.terminate();
        showScan(window.RC_RECEIPT.parse(res.data.text || ""));
      }).catch(function () {
        if (worker) worker.terminate();
        scanMsg('<p>&#128533; Sorry, the receipt reader didn\'t load. Check your connection and try again, or add items below.</p>');
      });
    }
    function showScan(res) {
      var found = res.found.filter(function (k) { return labels[k]; });
      if (!found.length) {
        scanMsg('<p>&#129300; We couldn\'t find any groceries on that one. Try again with the receipt flat, in good light, and filling the photo. Or add items below.</p>');
        return;
      }
      var rows = found.map(function (k) {
        var c = (res.counts && res.counts[k]) || 1;
        return '<li><label><input type="checkbox" checked data-scan="' + esc(k) + '" data-n="' + c + '"> <strong>' + esc(labels[k]) + "</strong>" + (c > 1 ? " &times;" + c : "") + "</label>" +
          '<input type="date" aria-label="Expiration date for ' + esc(labels[k]) + '" data-scan-date="' + esc(k) + '" value="' + defaultDate(k) + '"></li>';
      }).join("");
      var un = res.unmatched.length ? '<details class="kunmatched"><summary>' + res.unmatched.length + " line" + (res.unmatched.length === 1 ? "" : "s") +
        " we couldn't match</summary><p class=\"muted small\">" + res.unmatched.map(esc).join(" &middot; ") + '</p><p class="muted small">Add any of these yourself below.</p></details>' : "";
      scanMsg('<p>&#9989; Found <strong>' + found.length + "</strong> item" + (found.length === 1 ? "" : "s") +
        ". These dates are estimates. Change any that are wrong and untick anything we got wrong:</p>" +
        '<ul class="kscan-list">' + rows + "</ul>" + un +
        '<p><button type="button" class="btn" id="x-scan-add">Add ' + found.length + ' item' + (found.length === 1 ? "" : "s") + '</button> <button type="button" class="btn btn-ghost ksmall" id="x-scan-cancel">Cancel</button></p>');
    }
    document.getElementById("x-receipt-cam").addEventListener("change", onReceipt);
    document.getElementById("x-receipt-file").addEventListener("change", onReceipt);
    scanEl.addEventListener("change", function (e) {
      if (!e.target.matches("[data-scan]")) return;
      var n = scanEl.querySelectorAll("[data-scan]:checked").length, b = document.getElementById("x-scan-add");
      if (b) { b.textContent = "Add " + n + " item" + (n === 1 ? "" : "s"); b.disabled = !n; }
    });
    scanEl.addEventListener("click", function (e) {
      if (e.target.id === "x-scan-cancel") { scanEl.hidden = true; scanEl.innerHTML = ""; return; }
      if (e.target.id !== "x-scan-add") return;
      var total = 0, keys = [];
      scanEl.querySelectorAll("[data-scan]:checked").forEach(function (cb) {
        var k = cb.getAttribute("data-scan"), di = scanEl.querySelector('[data-scan-date="' + k + '"]');
        var q = Math.max(1, parseInt(cb.getAttribute("data-n"), 10) || 1);
        putItem(k, di && di.value ? di.value : null, q); total += q; keys.push(k);
      });
      store(); render();
      var got = items.filter(function (x) { return keys.indexOf(x.k) !== -1; });
      scanMsg("<p>&#127881; Added <strong>" + total + "</strong> item" + (total === 1 ? "" : "s") + ".</p>" +
        alarmHTML(got, "Last step: make your phone go off the day before anything expires.") );
    });

    // Re-check when the visitor comes back to the tab (dates roll over at midnight).
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { items = load("rc_kitchen", []).filter(function (it) { return it && labels[it.k]; }); render(); }
    });
    render();
  };
})();
