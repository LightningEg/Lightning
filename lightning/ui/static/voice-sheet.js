(() => {
  let active;
  window.lightningVoiceState = (id, state) => {
    if (active?.id === id) active.update(state);
  };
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
    const choices = box.querySelector("[data-voice-choices]");
    const prompt = status.textContent;
    const lang = box.querySelector("select");
    const discard = document.createElement("button");
    discard.type = "button";
    discard.className = "phone-chip";
    discard.textContent = say("Cancel recording", "إلغاء التسجيل");
    discard.onclick = stop;
    let follow = "";
    let amountQuestion = "";
    let categoryChoices = [];
    let unclearDate = false;
    const refresh = () => { box.hidden = !window.lightningVoiceAvailable || field("kind").value !== "out"; };
    let context;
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
          unavailable: say("On-device speech isn’t available. Check Android speech settings or type the expense.", "التعرّف على الصوت مش متاح. راجع إعدادات الصوت أو اكتب المصروف."),
          audio: say("Check that microphone access is on and close other recording apps.", "اتأكد إن الميكروفون شغّال واقفل أي تطبيق تاني بيسجّل."),
          busy: say("Speech recognition is busy. Try again in a moment.", "التعرّف على الصوت مشغول. جرّب كمان شوية."),
          timeout: say("Voice input timed out. Tap to retry or type the expense.", "انتهى وقت التسجيل. جرّب تاني أو اكتب المصروف."),
          permission: say("Allow microphone access in Android settings, or type the expense.", "اسمح باستخدام الميكروفون من إعدادات أندرويد أو اكتب المصروف."),
          language: say("Choose another speech language or install its offline language pack.", "اختار لغة تانية أو نزّل حزمة اللغة على الجهاز.")
        };
        status.textContent = errors[reason] || say("Couldn’t hear you. Try again or type.", "مسِمعتكش. جرّب تاني أو اكتب المصروف.");
        return;
      }
      context ||= window.lightningExpenseContext(form,box.dataset.voiceToday);
      const draft = window.lightningVoiceParse(text,context);
      choices.replaceChildren();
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
      if (!follow || follow === "date") {
        unclearDate = !draft.date || (follow === "date" && !draft.dateSpoken);
        write("date", unclearDate ? "" : draft.date);
      }
      if (!follow) write("counterparty",draft.payee);
      if (!follow || follow === "category_id") {
        write("category_id",draft.category);
        if (!follow || draft.choices.length) categoryChoices = draft.choices;
      }
      ask();
    }
    // Prepare a real link before the tap, including on WebViews without crypto.randomUUID.
    let nextId;
    function arm() {
      discard.remove();
      nextId = Array.from(crypto.getRandomValues(new Uint8Array(16)),
        byte => byte.toString(16).padStart(2, "0")).join("");
      const language = lang.value === "ar-EG" ? "ar-EG" : "en-US";
      mic.href = "/_voice/record?id=" + nextId + "&lang=" + language;
      mic.textContent = micLabel;
    }
    function cancelNative(id) {
      const link = document.createElement("a");
      link.dataset.noSwap = "";
      link.dataset.voiceCancel = "";
      link.href = "/_voice/cancel?id=" + id;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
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
        if (active.listening) {
          status.textContent = say("Listening… Tap stop when done.", "سامعك… اضغط إيقاف لما تخلص.");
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
      active = {id, receive, update, timer: setTimeout(expire, 4000),
        unchanged: () => initial.every(([name, value]) => field(name).value === value)};
      mic.textContent = say("Cancel recording", "إلغاء التسجيل");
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
