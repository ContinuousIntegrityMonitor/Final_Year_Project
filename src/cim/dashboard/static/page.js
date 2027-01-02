(function () {
  var root = document.documentElement;
  var rail = document.querySelector(".rail");
  var menu = document.getElementById("menu");
  var pause = document.getElementById("pause");
  var live = document.getElementById("live-state");
  var form = document.getElementById("account-form");
  var home = document.title;
  var paused = false;

  function read(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, value) {
    try {
      if (value === null) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
      return true;
    } catch (e) { return false; }
  }

  // Sections. The address names the open one, so Back, bookmarks and links work.
  function current() {
    var target = document.getElementById(location.hash.slice(1));
    var view = target && target.closest(".view");
    return view || document.querySelector(".view:not([hidden])");
  }
  function show(moveFocus) {
    var open = current();
    document.querySelectorAll(".view").forEach(function (view) { view.hidden = view !== open; });
    document.querySelectorAll(".rail a").forEach(function (link) {
      if (link.getAttribute("href") === "#" + open.id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    document.title = open.id === "home" ? home : open.getAttribute("data-title") + ", CIM";
    if (!moveFocus) return;
    rail.classList.remove("open");
    menu.setAttribute("aria-expanded", "false");
    var target = document.getElementById(location.hash.slice(1));
    if (target && target !== open && open.contains(target)) {
      for (var fold = target; fold; fold = fold.parentElement) {
        if (fold.tagName === "DETAILS") fold.open = true;
      }
      target.scrollIntoView();
      target.querySelector("h2, summary").focus({ preventScroll: true });
    } else {
      window.scrollTo(0, 0);
      open.querySelector("h1").focus({ preventScroll: true });
    }
  }
  window.addEventListener("hashchange", function () {
    if (location.hash !== "#main") show(true);  // the skip link stays in the open section
  });
  menu.addEventListener("click", function () {
    menu.setAttribute("aria-expanded", String(rail.classList.toggle("open")));
  });

  // Times are stored in UTC. Readers get their own clock, and "today" where that is true.
  function localTime(el) {
    var when = new Date(el.getAttribute("datetime"));
    if (isNaN(when)) return;
    var clock = when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    var now = new Date();
    var yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    var day = when.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
    if (when.toDateString() === now.toDateString()) day = "Today";
    else if (when.toDateString() === yesterday.toDateString()) day = "Yesterday";
    el.textContent = day + ", " + clock;
  }

  // The account: kept in this browser, never sent anywhere.
  var account = {};
  try { account = JSON.parse(read("cim-account")) || {}; } catch (e) { account = {}; }
  function look() {
    var theme = account.theme;
    if (theme !== "light" && theme !== "dark") {
      theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    if (theme === "dark") root.setAttribute("data-theme", "dark");
    else root.removeAttribute("data-theme");
    root.style.fontSize = account.size === "large" ? "118.75%" : "";
  }
  function personal() {
    var link = document.getElementById("account-name");
    if (link) link.textContent = account.name || "Your account";
    document.querySelectorAll(".helper").forEach(function (el) {
      if (!el.dataset.words) el.dataset.words = el.textContent;
      var reach = account.contact ? " (" + account.contact + ")" : "";
      el.textContent = account.helper ? account.helper + reach : el.dataset.words;
    });
  }
  ["name", "helper", "contact", "theme", "size"].forEach(function (key) {
    if (account[key]) form.elements[key].value = account[key];
  });
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    account = {};
    ["name", "helper", "contact", "theme", "size"].forEach(function (key) {
      account[key] = form.elements[key].value.trim();
    });
    var kept = write("cim-account", JSON.stringify(account));
    document.getElementById("saved").textContent = kept
      ? "Saved in this browser." : "This browser does not allow saving, so it lasts until you close the page.";
    look();
    personal();
  });
  document.getElementById("forget").addEventListener("click", function () {
    account = {};
    write("cim-account", null);
    form.reset();
    document.getElementById("saved").textContent = "Removed from this browser.";
    look();
    personal();
  });

  // Find a tool or skill by name, or show one state only.
  function filter(view) {
    var words = view.querySelector(".find input").value.trim().toLowerCase();
    var state = view.querySelector(".find select").value;
    var active = words !== "" || state !== "";
    var found = 0;
    view.querySelectorAll(".things > li").forEach(function (row) {
      var text = "";  // without "Why CIM says this", which says "internet" about every skill
      Array.prototype.forEach.call(row.children, function (part) {
        if (!part.classList.contains("why")) text += " " + part.textContent;
      });
      var hit = text.toLowerCase().indexOf(words) >= 0 &&
        (state === "" || row.getAttribute("data-state") === state);
      row.hidden = !hit;
      if (hit) found += 1;
    });
    view.querySelectorAll(".group").forEach(function (group) {
      group.hidden = active && !group.querySelector(".things > li:not([hidden])");
      group.querySelectorAll("details:not(.why)").forEach(function (fold) {
        if (active && !fold.open) { fold.open = true; fold.dataset.auto = "1"; }
        if (!active && fold.dataset.auto) { fold.open = false; delete fold.dataset.auto; }
      });
    });
    var line = view.querySelector(".nothing");
    line.textContent = !active ? "" : found === 0
      ? "Nothing matches. Try a shorter word, or show all states."
      : found === 1 ? "1 match." : found + " matches.";
  }
  var lists = [];
  document.querySelectorAll(".find").forEach(function (find) {
    var view = find.closest(".view");
    lists.push(view);
    find.addEventListener("input", function () { filter(view); });
  });

  function dress() {
    document.querySelectorAll("time[datetime]").forEach(localTime);
    personal();
    lists.forEach(filter);
    show(false);
  }

  // Swap only the parts that changed. Opened details stay open and focus stays where it was.
  var shown = {};
  document.querySelectorAll("[data-part]").forEach(function (part) {
    shown[part.id] = part.getAttribute("data-part");
  });
  function swap(next) {
    var changed = false;
    next.querySelectorAll("[data-part]").forEach(function (fresh) {
      var old = document.getElementById(fresh.id);
      var mark = fresh.getAttribute("data-part");
      if (!old || shown[fresh.id] === mark) return;
      shown[fresh.id] = mark;
      changed = true;
      var open = {};
      old.querySelectorAll("details[id]").forEach(function (box) { open[box.id] = box.open; });
      var active = old.contains(document.activeElement) ? document.activeElement : null;
      var box = active && active.closest("details[id]");
      var focusId = active && active.id;
      var href = active && active.getAttribute("href");
      old.innerHTML = fresh.innerHTML;
      old.querySelectorAll("details[id]").forEach(function (item) {
        if (open[item.id] !== undefined) item.open = open[item.id];
      });
      var target = focusId && document.getElementById(focusId);
      if (!target && href) target = old.querySelector('a[href="' + CSS.escape(href) + '"]');
      if (!target && box && document.getElementById(box.id)) {
        target = document.getElementById(box.id).querySelector("summary");
      }
      if (target) target.focus({ preventScroll: true });
    });
    if (changed) dress();
  }
  function offline() {
    // No answer: what is on screen is no longer checked, so it must not look fine.
    if (root.classList.contains("lost")) return;
    root.classList.add("lost");
    live.textContent = "Not connected.";
    document.getElementById("offline").hidden = false;
  }
  function tick() {
    if (paused) return;
    fetch("/", { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) throw new Error("page " + response.status);
        return response.text();
      })
      .then(function (text) {
        if (paused) return;
        swap(new DOMParser().parseFromString(text, "text/html"));
        root.classList.remove("lost");
        document.getElementById("offline").hidden = true;
        live.textContent = "This page updates by itself.";
      })
      .catch(offline);
  }
  if (document.body.hasAttribute("data-live")) {
    setInterval(tick, 3000);
    pause.addEventListener("click", function () {
      paused = !paused;
      pause.textContent = paused ? "Resume updates" : "Pause updates";
      if (paused) live.textContent = "Updates are paused.";
      else { live.textContent = "Updating."; tick(); }
    });
  } else {
    live.textContent = "This is a saved copy. It does not update.";
    pause.hidden = true;
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-action]");
    if (!button) return;
    fetch("/api/call", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CIM-Demo-Token": document.body.getAttribute("data-demo-token") || ""
      },
      body: JSON.stringify({ action: button.getAttribute("data-action") })
    })
      .then(function (response) {
        if (!response.ok) throw new Error("call " + response.status);
        return response.json();
      })
      .then(function (data) {
        document.getElementById("exchange").hidden = data.schema === undefined;
        ["schema", "input", "output"].forEach(function (name) {
          document.getElementById("ex-" + name).textContent =
            JSON.stringify(data[name] || {}, null, 2);
        });
        tick();
      })
      .catch(offline);
  });

  look();
  dress();
})();
