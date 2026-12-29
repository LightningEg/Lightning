# How Lightning is built

Lightning is one program that runs entirely on your device. It has a small web server that only that device can reach,
an encrypted database, and screens drawn as web pages inside an app window.

```mermaid
flowchart LR
  Person((You)) --> Screens[Screens<br/>app window]
  Screens --> Rules[Money rules<br/>Python]
  Rules --> Data[(Encrypted database<br/>on your device)]
  Online[Price and exchange rate sources] --> Rules
  Phone[Phone] <-->|your home network| PC[Paired PC]
```

## The parts

| Part | What it does | Built with |
|---|---|---|
| Screens | Show figures and take input, in English and right-to-left Arabic | HTML templates, CSS, a little JavaScript, FastAPI |
| Money rules | Every calculation: balances, budgets, returns, safe to spend | Python |
| Database | One file for each profile | SQLite, encrypted with SQLCipher |
| Windows app | A window around the program, shipped as a ZIP | WebView2, PyInstaller |
| Android app | The same program inside the phone, plus SMS and fingerprint | Python embedded in an Android app, Java |

## The ideas that hold it together

1. **Three kinds of numbers.** The *ledger* is real money. The *plan* is what you expect, and moves nothing. *Reports*
   are worked out when you open them and are not stored.
2. **One place to write money.** Only one service may add or change ledger entries, so every screen obeys the same rules.
3. **One formula for each figure.** A number has one name and one calculation, wherever it appears.
4. **Screens never calculate.** They only show what the money rules return.
5. **Exact amounts.** Money is never stored as a floating point number.
6. **Layers.** Code may only use the layers below it, and an automated test enforces this.

## Security

- The database has a random key, locked by your password, and separately by four numbers you pick plus a hidden key that stays on your device.
- Losing the password and one of the other two means the data cannot be recovered.
- The app locks after 15 idle minutes, unless you chose to stay signed in on the phone.
- A copied database is unreadable without its key file. Nothing protects an unlocked device from malware.

## Phone and PC

One device, usually the phone, holds the official copy. A paired PC borrows it over your home network, makes changes and
hands it back, so only one device writes at a time.

## Quality

Automated tests run on every change, including one that lives a user's whole year through the screens.

**More:** [what the app does](product.md) · [the full technical reference](../ai/ARCHITECTURE.md), which is long and
written for AI sessions and developers
