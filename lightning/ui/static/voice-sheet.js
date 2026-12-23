(() => {
  let active, fetching;
  const LEARNT = "lightning-voice-learnt";  // the sentence is shown until it has worked once on this phone
  const learnt = () => { try { return !!localStorage.getItem(LEARNT); } catch (_) { return false; } };
  const learn = () => { try { localStorage.setItem(LEARNT, "1"); } catch (_) { /* shown again next time */ } };
  window.lightningVoiceState = (id, state) => {
    if (active?.id === id) active.update(state);
    else if (fetching?.id === id) fetching.update(state);
  };
  // The words so far; done: the person paused after them.
  window.lightningVoiceHeard = (id, words, done) => { if (active?.id === id) active.hear(words, done); };
  // How loud the voice is, as Android measures it: about -2 dB in a quiet room, about 10 when someone speaks up.
  window.lightningVoiceLevel = (id, level) => { if (active?.id === id) active.level(Math.min(1, Math.max(0, (level + 1) / 10))); };
  window.lightningVoiceResult = (id, text, reason) => {
    if (active?.id !== id) return;
    clearTimeout(active.timer);
    const {receive, unchanged} = active;
    active = null;
    receive(unchanged() ? text : null, reason);
  };
  window.lightningInitVoice = (form) => {
    const box = form.querySelector("[data-voice-entry]");
    if (!box) return;
    const field = name => form.elements.namedItem(name);
    const ar = document.documentElement.lang.startsWith("ar");
    const say = (en, arabic) => ar ? arabic : en;
    const status = box.querySelector("[data-voice-status]");
    const mic = box.querySelector("[data-voice-mic]");
    const micLabel = mic.textContent;
    const wave = box.querySelector(".voice-wave");
    const show = state => {
      box.dataset.voiceState = state;
      status.classList.remove("is-heard");
      wave.style.setProperty("--voice", "0");
    };
    const choices = box.querySelector("[data-voice-choices]");
    const prompt = status.textContent;
    const lang = form.querySelector("[data-voice-language]");
    const discard = document.createElement("button");
    discard.type = "button";
    discard.className = "phone-chip";
    discard.textContent = say("Cancel recording", "إلغاء التسجيل");
    discard.onclick = stop;
    const example = say("150 pounds, fuel, yesterday", "١٥٠ جنيه، بنزين، امبارح");
    const spoken = () => lang.value === "ar-EG" ? say("Arabic", "العربي") : say("English", "الإنجليزي");
    let missed = false;  // the last try was not understood: the next one shows the sentence again
    let follow = "";
    let amountQuestion = "";
    let categoryChoices = [];
    let guesses = [];  // what a word nobody knows was probably meant to be
    let unclearDate = false;
    const refresh = () => { box.hidden = !window.lightningVoiceAvailable || field("kind").value !== "out"; };
    let context;
    const names = () => context ||= window.lightningExpenseContext(form,box.dataset.voiceToday);
    form.addEventListener("change", refresh);
    refresh();

    function write(name, value) {
      const input = field(name);
      input.value = value;
      input.dispatchEvent(new Event(name === "category_id" ? "change" : "input", {bubbles:true}));
    }
    function ask() {
      follow = ["amount","date","category_id"].find(name => !field(name).value) || "";
      const questions = {amount:say("How much did you spend?", "دفعت كام؟"), date:say("Which day?", "كان يوم إيه؟"),
        category_id:say("Which category?", "أنهي فئة؟")};
      const amountQuestions = {
        confirm: say("What exact amount should I record?", "أسجّل كام بالضبط؟"),
        currency: say("This account uses EGP. How many Egyptian pounds did you pay?", "الحساب ده بالجنيه المصري. دفعت كام بالمصري؟"),
        total: say("What was the total you actually spent?", "إجمالي اللي صرفته فعلاً كام؟"),
        multiple: say("I heard several amounts. How much did you actually spend?", "سمعت أكتر من مبلغ. صرفت كام فعلاً؟")
      };
      if (amountQuestions[amountQuestion]) questions.amount = amountQuestions[amountQuestion];
      if (unclearDate) questions.date = say("Which date did you mean? Say the day and month, or pick a date.", "تقصد تاريخ إيه؟ قول اليوم والشهر أو اختار التاريخ.");
      choices.replaceChildren();
      if (follow === "category_id" && categoryChoices.length) {
        questions.category_id = say("Which category fits this expense?", "أنهي فئة تناسب المصروف ده؟");
        for (const item of categoryChoices) choice(item.label, () => { write("category_id", item.value); ask(); });
      } else if (follow === "category_id" && guesses.length) {
        questions.category_id = say("Did you mean…", "تقصد…");
        for (const item of guesses) choice(item.label, () => {
          if (item.payee) write("counterparty", item.payee);
          if (item.category) write("category_id", item.category);
          guesses = [];
          ask();
        });
      }
      status.textContent = questions[follow] || say("Review, then save your expense.", "راجع المصروف وبعدين احفظه.");
      if (follow === "amount") field("amount").focus();
    }
    function choice(label, select) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "phone-chip";
      button.textContent = label;
      button.onclick = () => { choices.replaceChildren(); select(); };
      choices.append(button);
    }
    function receive(text, reason) {
      arm();
      if (!box.isConnected || box.hidden || box.closest("dialog:not([open])")) return;
      if (text === null) {
        ask();
        return;
      }
      if (!text) {
        const errors = {
          tap: say("Tap the microphone again to start recording.", "اضغط على الميكروفون تاني عشان تبدأ التسجيل."),
          download: say(`${spoken()} speech isn’t on this phone yet.`, `الكلام ب${spoken()} لسه مش على الموبايل ده.`),
          downloading: say(`Android is still downloading ${spoken()} speech. Try again in a few minutes.`, `أندرويد لسه بينزّل ${spoken()}. جرّب كمان كام دقيقة.`),
          service: say("The phone’s speech service stopped. Tap to try again.", "خدمة الصوت على الموبايل وقفت. اضغط وجرّب تاني."),
          unavailable: say("On-device speech isn’t available. Check Android speech settings or use the keypad.", "التعرّف على الصوت مش متاح. راجع إعدادات الصوت أو استخدم لوحة الأرقام."),
          audio: say("Check that microphone access is on and close other recording apps.", "اتأكد إن الميكروفون شغّال واقفل أي تطبيق تاني بيسجّل."),
          busy: say("Speech recognition is busy. Try again in a moment.", "التعرّف على الصوت مشغول. جرّب كمان شوية."),
          timeout: say("Voice input timed out. Tap to retry or use the keypad.", "انتهى وقت التسجيل. جرّب تاني أو استخدم لوحة الأرقام."),
          permission: say("Allow microphone access in Android settings, or use the keypad.", "اسمح باستخدام الميكروفون من إعدادات أندرويد أو استخدم لوحة الأرقام."),
          language: say(`This phone can’t understand ${spoken()} offline. Choose another language or type.`, `الموبايل ده مش بيفهم ${spoken()} من غير إنترنت. اختار لغة تانية أو استخدم لوحة الأرقام.`)
        };
        missed = !errors[reason];
        status.textContent = errors[reason] || (follow ? say("Didn’t catch that. Try again or type.", "مسِمعتكش. جرّب تاني أو اكتب.")
          : say(`Didn’t catch that. Say: ${example}`, `مسِمعتكش. قول: ${example}`));
        choices.replaceChildren();
        if (reason === "download") choice(say(`Download ${spoken()}`, `نزّل ${spoken()}`), fetchLanguage);
        if (reason === "download" || reason === "language") {
          const other = [...lang.options].find(option => !option.selected);
          choice(other.value === "ar-EG" ? say("Speak Arabic", "اتكلم عربي") : say("Speak English", "اتكلم إنجليزي"), () => {
            lang.value = other.value;
            lang.dispatchEvent(new Event("change", {bubbles:true}));
            status.textContent = say("Tap the microphone.", "اضغط على الميكروفون.");
          });
        }
        return;
      }
      const draft = window.lightningVoiceParse(text,names());
      if (follow && draft.whole) follow = "";  // a whole new sentence, not the answer to the question
      choices.replaceChildren();
      if (!follow) {
        missed = !draft.amount && !draft.amountQuestion;
        if (draft.amount && (draft.category || draft.payee || draft.choices.length)) learn();
      }
      const phrases = text.split(/\s+(?:and\s+|و\s*)/iu);
      const change = /(?:change|back|باقي|الباقي|الباقى|رجعلي|خدت)/i.test(text);
      if (!follow && !change && draft.amountQuestion === "multiple" && draft.multipleAmounts && phrases.length > 1 && phrases.every(p => {
        const part = window.lightningVoiceParse(p, context);
        return part.amount && (part.category || part.payee);
      })) {
        status.textContent = say("Which expense first?", "نبدأ بأنهي مصروف؟");
        for (const phrase of phrases) choice(phrase, () => receive(phrase));
        return;
      }
      if (!follow || follow === "amount") {
        amountQuestion = draft.amountQuestion;
        write("amount", draft.amount);
      }
      if (!follow || follow === "date" || (draft.dateSpoken && draft.date)) {
        unclearDate = !draft.date || (follow === "date" && !draft.dateSpoken);
        write("date", unclearDate ? "" : draft.date);
      }
      if (!follow || draft.payee) write("counterparty",draft.payee);
      if (!follow || follow === "category_id" || draft.category) {
        write("category_id",draft.category);
        if (!follow || draft.choices.length) categoryChoices = draft.choices;
        if (!follow || draft.guesses.length) guesses = draft.guesses;
      }
      ask();
    }
    // Prepare a real link before the tap, including on WebViews without crypto.randomUUID.
    let nextId;
    const language = () => lang.value === "ar-EG" ? "ar-EG" : "en-US";  // only ever one of the two, never the field's text
    function arm() {
      show("");
      discard.remove();
      nextId = Array.from(crypto.getRandomValues(new Uint8Array(16)),
        byte => byte.toString(16).padStart(2, "0")).join("");
      mic.href = "/_voice/record?id=" + nextId + "&names=" + encodeURIComponent(window.lightningVoiceNames(names())) + "&lang=" + language();
      mic.textContent = micLabel;
    }
    function command(name, id, query = "") {
      const link = document.createElement("a");
      link.dataset.noSwap = "";
      link.dataset[{cancel:"voiceCancel", finish:"voiceFinish"}[name] || "voiceDownload"] = "";
      link.href = "/_voice/" + name + "?id=" + id + query;
      link.hidden = true;
      document.body.append(link);
      window.lightningVoiceCommand = Date.now();
      link.click();
      link.remove();
    }
    const cancelNative = id => command("cancel", id);
    function fetchLanguage() {
      const id = nextId;
      const name = spoken();
      const states = {
        "download-started": say(`Android is downloading ${name}. Try the mic in a few minutes.`, `أندرويد بينزّل ${name}. جرّب الميكروفون كمان كام دقيقة.`),
        "download-ready": say(`${name} is ready. Tap the microphone.`, `${name} جاهز. اضغط على الميكروفون.`),
        "download-failed": say(`Couldn’t download ${name}. Look for speech recognition in Android settings.`, `${name} منزلش. دوّر على التعرّف على الصوت في إعدادات أندرويد.`)
      };
      fetching = {id, update: state => { if (box.isConnected && !active && states[state]) status.textContent = states[state]; }};
      arm();
      command("download", id, "&lang=" + language());
    }
    function stop() {
      if (active?.receive !== receive) return;
      const {id, timer} = active;
      clearTimeout(timer);
      active = null;
      arm();
      status.textContent = prompt;
      if (follow) ask();
      cancelNative(id);
    }
    arm();
    form.addEventListener("lightning:stop-dictation", stop);
    lang.addEventListener("change", () => active?.receive === receive ? stop() : arm());
    box.closest("dialog")?.addEventListener("close", stop, {once:true});
    // WebView can drop the compatibility click when the sheet shifts under a finger.
    // Activate once on a short, stationary touch while the user gesture is still live.
    let touch, touchTime;
    mic.addEventListener("touchstart", event => {
      touchTime = event.timeStamp;
      touch = event.touches.length === 1 ? event.touches[0] : null;
    }, {passive:true});
    mic.addEventListener("touchcancel", () => { touch = null; });
    mic.addEventListener("touchend", event => {
      const start = touch;
      touch = null;
      const end = event.changedTouches[0];
      if (!event.isTrusted || !event.cancelable || !start || event.touches.length || event.timeStamp - touchTime > 500 ||
          start.identifier !== end.identifier ||
          Math.hypot(end.clientX - start.clientX, end.clientY - start.clientY) > 10) return;
      event.preventDefault();  // suppress the second click that would cancel the recording
      mic.click();
    }, {passive:false});
    mic.addEventListener("click", event => {
      window.lightningVoiceCommand = Date.now();
      if (active?.receive === receive) {
        if (active.listening) {
          // Let the tapped finish link reach Android and retain this request for its result.
          active.update("processing");
          return;
        }
        event.preventDefault();
        stop();
        return;
      }
      if (follow && field(follow).value) ask();
      if (!follow) choices.replaceChildren();
      const id = nextId;
      const initial = ["amount", "date", "counterparty", "category_id"].map(name => [name, field(name).value]);
      const expire = () => {
        if (active?.id !== id) return;
        window.lightningVoiceResult(id, "", "timeout");
        cancelNative(id);
      };
      const update = state => {
        if (active.processing) return;
        active.listening = state === "listening";
        active.processing = state === "processing";
        show(active.processing ? "processing" : active.listening ? "listening" : "starting");
        if (active.listening) {
          status.textContent = !follow && (missed || !learnt()) ? say(`Listening… Say: ${example}`, `سامعك… قول: ${example}`)
            : say("Listening… Tap stop when done.", "سامعك… اضغط إيقاف لما تخلص.");
          mic.href = "/_voice/finish?id=" + id;
          mic.textContent = say("Finish dictation", "إنهاء التسجيل");
          choices.replaceChildren(discard);
        }
        if (active.processing) {
          discard.remove();
          mic.textContent = say("Cancel recording", "إلغاء التسجيل");
          status.textContent = say("Processing speech…", "بنفهم التسجيل…");
        }
        // Give Android time for permission and recognition only once it acknowledges this tap.
        clearTimeout(active.timer);
        active.timer = setTimeout(expire, active.processing ? 9000 : 32000);
      };
      // Everything is there, the day too: no need to wait for the pause to end.
      let measured = false;
      const hear = (words, done) => {
        if (!active.listening) return;
        if (!measured) {  // a phone that never says how loud it is: every new word is one beat
          wave.style.setProperty("--voice", ".8");
          setTimeout(() => wave.style.setProperty("--voice", "0"), 180);
        }
        status.textContent = words;
        status.classList.add("is-heard");
        if (!done || follow) return;
        const draft = window.lightningVoiceParse(words, names());
        if (draft.amount && draft.category && draft.dateSpoken && draft.date) command("finish", id);
      };
      active = {id, receive, update, hear, level: value => {
        measured = true;
        wave.style.setProperty("--voice", value.toFixed(2));
      }, timer: setTimeout(expire, 4000),
        unchanged: () => initial.every(([name, value]) => field(name).value === value)};
      mic.textContent = say("Cancel recording", "إلغاء التسجيل");
      show("starting");
      status.textContent = say("Starting microphone…", "بنشغّل الميكروفون…");
    });
    form.addEventListener("change", e => {
      if (e.target.name === "kind") {
        stop();
        follow = "";
        status.textContent = prompt;
        choices.replaceChildren();
      } else if (follow && e.target.name === follow && e.target.value && e.isTrusted) ask();
    });
  };
})();
