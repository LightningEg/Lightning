# r67 evidence: wording seen on screen

Every line was found on a page drawn in Arabic from PR 958 (`b36ba72b`), sample year, `LIGHTNING_TODAY=2026-10-02`. *Pages* counts the
page views it appears on, out of 1,633; the address is one example. `pc-empty` and `phone-empty` are a new person's app.

## Home

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| مساء النور | مساء الخير («مساء النور» is what you answer, not how you greet; shown from 12:00 to 17:00) | tone | medium | 14 | `pc /` |
| 82,455 لسه ملهمش دور في خطتك. إديله دور: | لسه مش محطوطين في خطتك | translated word for word | medium | 8 | `pc /` |
| 82,455 لسه ملهمش دور في خطتك. إديله دور: | تحب تعمل بيهم إيه؟ | translated word for word | medium | 8 | `pc /` |
| 12,239 من دخلك لسه ملهاش شغلانة. | «لسه ما اتوزعتش» (money does not take a «شغلانة») | translated word for word | medium | 19 | `pc /budget` |
| 12 تانيين يقدروا يستنوا | و١٢ حاجة تانية ممكن تستنى | broken grammar | medium | 7 | `pc /` |
| الحق نفسك | اللي فاتك | tone | medium | 2 | `phone /catch-up` |
| 3 تغييرات تبص عليها | تغييرات محتاجة مراجعة | tone | low | 16 | `pc /budget` |
| Nothing متأخر. | مفيش حاجة متأخرة | broken grammar | high | 2 | `pc /catch-up` |
| الصفحة دي راحت بعيد | الصفحة دي مش موجودة | translated word for word | low | 68 | `pc /add-transaction` |
| المركز المالي كما في النهارده. | لحد النهارده | formal Arabic | medium | 10 | `pc /birdview/class/14?as_of=2026-10-02` |
| مركزك المالي | وضعك المالي | jargon | medium | 2 | `pc /money/report` |
| صافي التدفق | الفرق بين اللي دخل واللي خرج | jargon | low | 18 | `pc /birdview/expenses/detail` |
| لا يشمل الفلوس المحفوظة لحد تاني | من غير | formal Arabic | low | 10 | `pc /accounts/6/items/16/edit` |

## Spending

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| هل أقدر على هذا؟ | أقدر أشتريه؟ (the phone already says it) | formal Arabic | medium | 9 | `pc /budget` |
| الفلوس اللي خرجت زي 2026-09-01 إلى ٢ سبتمبر. | لحد ١ سبتمبر (a raw date inside the sentence) | formal and spoken mixed | medium | 8 | `pc-empty /spending/compare` |
| 0 مقارنة بـ2026-09-01 لحد ٢ سبتمبر | بـ ١ سبتمبر (a raw date inside the sentence) | formal and spoken mixed | medium | 8 | `pc /spending/compare` |
| هذه الفترة | الفترة دي | formal Arabic | medium | 289 | `pc /money/report` |
| لا إنفاق في أي من الفترتين. | مفيش مصروف في الفترتين | formal Arabic | medium | 15 | `pc-empty /spending/compare` |
| وتيرة الخطة 1,245 | معدل الخطة | formal Arabic | medium | 9 | `pc /budget` |
| أسرع من المعدل: صرفت 65٪ وعدّى 6٪ من الشهر | بتصرف أسرع من المعتاد | translated word for word | medium | 5 | `pc /budget/category/5/sheet?month=2026-10` |
| عوامل التسييل | لو بعت دلوقتي هيوصلك كام % | jargon | medium | 21 | `pc /birdview/settings` |
| معامل البيع | لو بعت دلوقتي هيوصلك كام % | jargon | medium | 10 | `pc /birdview/settings` |
| التأكيد بيشغّل تخصيص النقدية. | لما تأكّد، الفلوس بتتوزّع | jargon | medium | 16 | `pc /budget` |
| 7 حدود شكلها قديمة | حدود محتاجة تحديث | tone | low | 16 | `pc /budget` |
| خطة الشهر ده أعلى من المتاح للتخطيط بـ 2,155.73 ج.م. | خطة الشهر ده زيادة عن اللي معاك بـ | translated word for word | medium | 16 | `pc /budget` |

## Plan

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| ماذا لو؟ | إيه اللي يحصل لو… | formal Arabic | medium | 34 | `pc /catch-up` |
| ماذا تريد أن تتحقق منه؟ | عايز تجرّب إيه؟ | formal Arabic | medium | 9 | `pc /plan/scenarios` |
| اشترِ شيئًا | اشتريت حاجة | formal Arabic | medium | 9 | `pc /plan/scenarios` |
| الدخل يتأخر | قبضت متأخر | formal Arabic | medium | 9 | `pc /plan/scenarios` |
| فاتورة تتغير | فاتورة اتغيّرت | formal Arabic | medium | 9 | `pc /plan/scenarios` |
| كيف يُحسب هذا | بتتحسب إزاي؟ | formal Arabic | medium | 18 | `pc /plan/scenarios` |
| ما الالتزامات القادمة؟ | إيه اللي عليك الفترة الجاية؟ | formal Arabic | medium | 2 | `pc /plan/forecast` |
| تحويل 88,355 ج.م يحافظ على خطتك؛ المتوقع لحد القبض بعدها: 2,995 ج.م. | من غير ما يأثر على خطتك | formal Arabic | medium | 17 | `pc /plan/reserves` |
| إعادة تعبئة 133,201 رغم ذلك | برضه | formal Arabic | medium | 17 | `pc /plan/reserves` |
| … سينقص مال تحتاجه خطتك … | الخطة هتنقصها فلوس | formal Arabic | medium | 17 | `pc /plan/reserves` |
| أو اختر مبلغك بنفسك | أو اكتب المبلغ اللي يناسبك | formal Arabic | medium | 17 | `pc /plan/reserves` |
| حوّل أكثر | حوّل أكتر | formal and spoken mixed | low | 6 | `pc /plan/reserves` |
| عبّي على أقساط | كمّله على دفعات | translated word for word | medium | 6 | `pc /plan/reserves` |
| ناحية 6 شهور من المصروف | في الطريق لـ 6 شهور | translated word for word | medium | 6 | `pc /plan/reserves` |
| فاضل 4,500 للتمويل · لسه ما اتصرفش | فاضل … لحد ما يكمل | translated word for word | medium | 6 | `pc /plan/reserves` |
| … لا يُخصَّص شيء حتى تؤكد … | مفيش حاجة هتتوزّع غير لما تأكّد | formal Arabic | medium | 4 | `pc /payday` |
| … لن يتم أي تحويل بنكي … | مفيش فلوس هتتحوّل من البنك | formal Arabic | medium | 4 | `pc /payday` |
| … الخطة بيحسب … | الخطة بتحسب | broken grammar | medium | 11 | `phone /plan/reserves` |
| عشان الخطة يعرف إيه اللي داخل وإيه المستحق | عشان الخطة تعرف | broken grammar | medium | 2 | `pc /money/report` |
| خصص نقدية لخطة الشهر | وزّع فلوس الشهر | jargon | medium | 11 | `pc /payday` |
| المبالغ المحجوزة | فلوس على جنب (question for the owner; it is in the Glossary) | formal Arabic | low | 236 | `pc /accounts/1` |
| هذا الشهر مقابل الشهر الماضي | الشهر ده | formal Arabic | medium | 10 | `pc /plan/reserves` |

## Money

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| بقيت أغنى من يوم ٣٠ سبتمبر. بالدهب: 10.0 جرام عيار 21 زيادة. | ثروتك زادت من يوم | translated word for word | medium | 2 | `phone /money/report` |
| محفظة نقدية بيقول 10,564.00؟ | معاك كاش 10,564 فعلًا؟ | broken grammar | medium | 12 | `phone /accounts/2` |
| … لتغيير الملكية: اختيار الفلوس … | عشان تغيّر صاحب الفلوس: اختار هتتنقل من مين لمين. وسيب فئة المصروف فاضية. | broken grammar | medium | 3 | `pc /accounts/1/ownership/new` |
| … هل تتراجع عن هذا الاستيراد؟ … | تتراجع عن الاستيراد ده؟ | formal Arabic | medium | 5 | `pc /accounts/1/import/1` |
| … ستُحذف … | هتتمسح | formal Arabic | medium | 5 | `pc /accounts/1/import/1` |
| حد مديون لي | حد عليه لي فلوس | translated word for word | low | 8 | `pc /reimbursements` |
| أضف مقتنى مادي · Lightning | حاجة عندك (دهب، عربية، لاب توب…) | jargon | medium | 2 | `pc /accounts/6/items/new` |
| أصل مادي | حاجة عندك (دهب، عربية، لاب توب…) | jargon | medium | 53 | `pc /accounts` |
| غيّر الملكية | الفلوس دي بتاعة مين؟ (the phone already says it) | jargon | low | 17 | `pc /accounts/1` |
| 6,900 تانيين أمانة لغيرك | و٦٬٩٠٠ كمان أمانة لغيرك | broken grammar | medium | 10 | `pc /` |
| حد دفع مصروف بدلًا عنك | بدالك | formal and spoken mixed | low | 7 | `pc /accounts/1/ownership/new` |

## Transactions

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| اتعلمها: الصحة | احفظها كقاعدة: | wrong or misleading meaning | medium | 4 | `phone /counterparties` |
| اتعلّم: الصحة | احفظها كقاعدة: | wrong or misleading meaning | medium | 3 | `pc /counterparties` |
| اعمل بيها أكتر | حاجات تانية تعملها | translated word for word | medium | 3 | `phone /t/OUT-2026-08-12-001` |
| طرق العرض المحفوظة | العروض المحفوظة | formal Arabic | low | 358 | `pc /reports` |
| أضف وسم اختياري | أضف وسم (اختياري) | broken grammar | medium | 16 | `pc /rules/1/edit` |
| الحساب اختياري | الحساب (اختياري) | broken grammar | medium | 16 | `pc /rules/1/edit` |
| الملاحظات تحتوي على اختياري | الملاحظات فيها (اختياري) | broken grammar | medium | 16 | `pc /rules/1/edit` |
| خذ تحليلًا آخر | حلّل من تاني | formal Arabic | medium | 4 | `pc /counterparties` |
| عدّل واحدًا واحدًا | عدّلهم واحد واحد | formal Arabic | medium | 155 | `pc /accounts/1` |
| … أضف اسمًا بديلًا … | ضيف اسم تاني | formal Arabic | medium | 4 | `pc /counterparties` |
| هدايا مستلمة | هدايا جتلك | formal Arabic | medium | 394 | `pc /accounts/1` |
| إيجار مستلم | إيجار بتقبضه | formal Arabic | medium | 373 | `pc /accounts/1` |
| توزيع رأس المال | رأس مال رجعلك | translated word for word | low | 36 | `pc /budget?month=2026-10&open_group=all` |
| مفيش قاعدة بتبص على الاسم ده. | مفيش قاعدة للاسم ده | translated word for word | low | 6 | `pc /counterparties/1` |
| لازم اختيار فئتين ومبلغ. | لازم تختار… | broken grammar | medium | 84 | `pc /accounts/1` |

## Investments

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| الكمية المملوكة | معاك من (beside «٢٣٣ يوم»: it says "quantity owned: 233 days") | wrong or misleading meaning | high | 15 | `pc /accounts/6` |
| مقتنى أملكه بالفعل | استثمار عندي قبل كده | formal Arabic | medium | 52 | `pc /investments/new?kind=buy` |
| نفس الحساب (نقديته لدى الوسيط) | الكاش اللي عند السمسار | formal Arabic | medium | 41 | `pc /investments/315/edit` |
| المبلغ المُعاد من رأس المال (ج.م) | رأس المال اللي رجعلك | formal Arabic | medium | 4 | `pc /investments/new?kind=return_of_capital&account=4` |
| معدلات العائد الخالي من المخاطر التي كتبتها | عائد الشهادات اللي بتقارن بيه | jargon | medium | 4 | `pc /investments/holding/11` |
| العائد المرجّح بالوقت | العائد من غير تأثير مواعيد الإيداع والسحب | jargon | low | 6 | `pc /investments` |
| التعرّض | مرتبط بإيه | jargon | medium | 8 | `pc /investments/holding/11` |
| الأفق الزمني | ناوي تسيبه قد إيه | jargon | medium | 9 | `pc /investments/holding/11` |
| اشترِ شهادة تانية | اشتري شهادة تانية | formal Arabic | low | 6 | `pc /investments/holding/10` |
| وحدات داخلة ونقدية خارجة — بالتكلفة شامل الرسوم. | اشتريت: الوحدات زادت والكاش قل | jargon | medium | 13 | `pc /investments/new?kind=buy` |
| لم يتم التنزيل | ما اتنزّلش | formal Arabic | medium | 4 | `pc /investments/prices/markets` |
| لا يوجد | مفيش | formal Arabic | medium | 16 | `pc /investments/holding/11` |
| 9 حيازات | استثمارات | jargon | medium | 32 | `pc /birdview/class/14?as_of=2026-10-02` |
| المقتنيات | استثماراتك | jargon | medium | 114 | `pc /accounts/6` |

## Reports and checks

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| هذا الشهر مقابل الشهر الماضي | الشهر ده قصاد الشهر اللي فات | formal Arabic | medium | 4 | `pc /reports` |
| هذه السنة مقابل السنة الماضية | السنة دي قصاد السنة اللي فاتت | formal Arabic | medium | 4 | `pc /reports` |
| اطبع هذه الصفحة | اطبع الصفحة دي | formal Arabic | medium | 2 | `pc /reports` |
| عدّل كل هذه المعاملات | عدّل كل المعاملات دي | formal Arabic | medium | 15 | `pc /analysis/category/5` |
| لا طرق عرض محفوظة بعد. | لسه مفيش عروض محفوظة | formal Arabic | medium | 2 | `pc-empty /reports` |
| لم تُستورد كشوف بعد. | لسه ما استوردتش كشوف | formal Arabic | medium | 3 | `pc-empty /import` |
| لا توجد عملات تطابق البحث. | مفيش عملة بالاسم ده | formal Arabic | medium | 4 | `pc /settings?section=currencies` |
| جسر صافي ثروتك من أول الشهر لحد دلوقتي | صافي ثروتك اتغيّر ليه | jargon | medium | 2 | `pc /checks` |
| فعلي الميزانية يساوي المصروف المصنّف | المصروف الفعلي في الميزانية | jargon | medium | 2 | `pc /checks` |
| يحتاجك تحت | نبّهني لو أقل من (%) | translated word for word | medium | 4 | `pc /settings?section=financial-health` |
| الحد الأدنى الجيد | كويس لو أكتر من | formal Arabic | medium | 4 | `pc /settings?section=financial-health` |

## Settings

| Now | Suggested | Fault | Severity | Pages | Where |
| --- | --- | --- | --- | --- | --- |
| السمة | الشكل / الثيم (owner's word; the shop says «ثيمات», the page «شكل التطبيق») | formal Arabic | medium | 8 | `pc /settings` |
| نهارًا | نهاري | formal Arabic | medium | 8 | `pc /settings` |
| اتبع هذا الجهاز | زي الجهاز | formal Arabic | medium | 4 | `pc /settings` |
| المسرد | معاني الكلمات | formal Arabic | medium | 12 | `pc /settings` |
| نسخ احتياطي الآن | اعمل نسخة احتياطية دلوقتي | formal Arabic | medium | 8 | `pc /settings` |
| تعيين كنشطة | شغّلها | formal Arabic | medium | 1 | `pc /settings?section=currencies` |
| يفتح قاعدة بيانات فارغة. تُحفظ هذه بنسخة احتياطية. | بيفتح ملف فاضي | formal Arabic | medium | 4 | `pc /settings` |
| … كان اسمه المتاح للصرف قبل … | cut it: the English says it too; nobody needs the name it had before 18 November | tone | low | 4 | `pc /settings/glossary` |

## A number and its noun

The plural helper (`_COUNTED`, `lightning/ui/i18n.py`) knows 12 nouns. Every other counted word keeps one form for every number.

| Now | Fault | Pages | Where |
| --- | --- | --- | --- |
| 1 قطعة | one is the noun, then «واحدة/واحد», with no digit | 27 | `pc /accounts/6` |
| 8 وحدة | 3 to 10 take the plural | 26 | `pc /investments` |
| 1 شهادة | one is the noun, then «واحدة/واحد», with no digit | 20 | `pc /investments` |
| 15 أرصدة | 11 and up take the singular | 14 | `pc /catch-up` |
| 22 أسماء | 11 and up take the singular | 10 | `pc /birdview/expenses/month?period=month&month=2026-01` |
| 2 تغييرات | two is the dual, with no digit | 7 | `pc /needs-you` |
| 1 يوم | one is the noun, then «واحدة/واحد», with no digit | 6 | `pc /plan/upcoming?month=2026-10&day=2026-10-03&show=bills` |
| 4 حركة | 3 to 10 take the plural | 5 | `pc /money-from-others` |
| 180 قيود | 11 and up take the singular | 5 | `pc /accounts/1/import/1` |
| 2 قروض | two is the dual, with no digit | 4 | `pc /plan/loans` |
| 36 أسماء | 11 and up take the singular | 4 | `pc /counterparties` |
| 19 أسماء | 11 and up take the singular | 4 | `pc /birdview/expenses/month?period=month&month=2026-01` |
| 25 أسماء | 11 and up take the singular | 4 | `phone /birdview/expenses/month?period=month&month=2026-09` |
| 1 صف | one is the noun, then «واحدة/واحد», with no digit | 3 | `pc /accounts/1/import` |
| 2 حيازات | two is the dual, with no digit | 3 | `pc /money` |
| 27 قيود | 11 and up take the singular | 3 | `pc /import` |
| 102 قيود | 11 and up take the singular | 3 | `pc /import` |
| 1 رسالة | one is the noun, then «واحدة/واحد», with no digit | 2 | `phone /sms` |
| 3 حركة | 3 to 10 take the plural | 1 | `pc /investments/holding/11` |
| 2 معاملات | two is the dual, with no digit | 1 | `pc /settings/ask-ai` |
| 2 حركة | two is the dual, with no digit | 1 | `pc /investments/holding/13` |
| 2 حركات | two is the dual, with no digit | 1 | `phone /investments/report-detail?from=2026-09-01&to=2026-09-30&kind=flows` |
