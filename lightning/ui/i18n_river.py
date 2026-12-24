"""Egyptian Arabic for V2's own words (owner, 2026-12-23): the five main pages' answers, sheet names and lines. Keys are
the exact English strings; `i18n.py` merges this map into `ARABIC_UI`. Voice: guideline/brand-voice.md."""

RIVER_AR = {
    # Shared parts
    # Fewer taps to one thing (owner, 2026-12-24)
    'How much is it?': 'بكام؟', 'Yes': 'أيوه', 'No': 'لأ', 'Not yet': 'لسه', 'Not quite': 'مش أوي', 'you keep {amt} safe to spend': 'هيفضلك {amt} متاح للصرف',
    'it takes {amt} from your plan': 'هياخد {amt} من خطتك', 'you are {amt} short': 'ناقصك {amt}', 'it fits after {amt} arrives on {sa}': 'هتقدر بعد ما {amt} يوصلوا يوم {sa}',
    '{amt} left at your lowest, on {sa}': 'هيفضل {amt} في أقل نقطة، يوم {sa}', '{amt} short on {sa}': 'ناقص {amt} يوم {sa}', '{name} is {amt} short on {sa}': '{name} ناقصه {amt} يوم {sa}',
    'This purchase': 'الشراء ده', 'You keep': 'هيفضلك', 'From your plan': 'من خطتك', 'Short by': 'ناقص', 'Short until then': 'ناقص لحد وقتها',
    'Share it out': 'وزّعه', '{n}% of what you invest': '{n}٪ من استثماراتك', '{amt} in a usual month': '{amt} في الشهر المعتاد', 'Six months': 'ست شهور', 'The year': 'السنة',
    'Every category': 'كل فئة', 'Everyone you paid': 'كل اللي دفعتلهم', '1 category': 'فئة واحدة', '{n} categories': '{n} فئات', '1 more name': 'اسم كمان', '{n} more names': '{n} أسماء تانية',
    'the same': 'زي ما هي', 'against {month}': 'مقارنة بـ{month}', 'against the first {n} days of {month}': 'مقارنة بأول {n} يوم من {month}', 'against the period before': 'مقارنة بالفترة اللي قبلها',
    'Cash from today to {sa}': 'فلوسك من النهارده لحد {sa}',
    'Due in {n} days': 'مستحق بعد {n} يوم', 'Due tomorrow': 'مستحق بكرة', 'Even pace': 'معدّل ثابت', 'Usual pace': 'معدّلك المعتاد',
    'Pay {amt}': 'ادفع {amt}', '{amt} at its lowest': '{amt} في أقل نقطة',
    'What is left of everyday money, day by day': 'الباقي من مصروف كل يوم، يوم بيوم',
    'What was spent by each day of the month': 'اللي اتصرف لحد كل يوم في الشهر',
    'Then what is promised': 'وبعدها اللي محجوز',
    # Home
    'Open Forecast': 'افتح التوقع', 'Month report': 'تقرير الشهر', 'Spending in tables': 'الإنفاق في جداول',
    'Everyday money': 'مصروف كل يوم', 'All {n} payments': 'كل الدفعات ({n})', '{n} more can wait': "وفيه {n} كمان ممكن تستنى",
    'Charts': 'الرسوم البيانية', 'From a bank message': 'من رسالة البنك', '{amt} spent by then': 'اتصرف {amt} لحد وقتها',
    'Pace': 'المعدّل', 'Days': 'الأيام', 'Months': 'الشهور', '{month} by then: {amt}': '{month} لحد وقتها: {amt}', 'Your usual by then: {amt}': 'المعتاد لحد وقتها: {amt}',
    'Until payday': 'لحد القبض', 'payday today': 'القبض النهارده', 'payday tomorrow': 'القبض بكرة', 'payday in {n} days': 'القبض بعد {n} يوم',
    'until {sa}': 'لحد {sa}', 'for the next {n} days': 'للـ{n} يوم الجايين', '{currency} a day': '{currency} في اليوم', '{amt} a day': '{amt} في اليوم',
    'after what is promised over the next 3 months': 'بعد اللي محجوز لـ3 شهور جايين', 'More is promised than your free cash holds.': "اللي محجوز أكتر من الكاش المتاح.",
    'Over your safe money': 'عدّيت المتاح للصرف', 'You are almost set': 'قربت تخلّص', 'of {n} steps done': 'من {n} خطوات خلصت', 'Start here': 'ابدأ من هنا',
    'Left this month': 'الباقي الشهر ده', 'spent today': 'اتصرف النهارده', 'spent this month': 'اتصرف الشهر ده', '{amt} more than an even pace': '{amt} أكتر من المعدّل الثابت',
    'See it in Plan': 'شوفها في الخطة', 'No payments yet.': 'مفيش دفعات لسه.',
    # Spending, The month and All categories
    'All categories': 'كل الفئات', 'over your limits': 'فوق حدودك', 'Limits': 'الحدود', 'Edit limits': 'عدّل الحدود', 'Adjust limits': 'ظبّط الحدود',
    'Against last month': 'مقارنة بالشهر اللي فات', 'Against your usual': 'مقارنة بالمعتاد', 'Your usual': 'المعتاد', 'the first {n} days of each': 'أول {n} يوم من كل شهر', 'the whole month': 'الشهر كله',
    'The whole month': 'الشهر كله', 'The whole period': 'الفترة كلها', '{n} more categories': '{n} فئات تانية', '{was} before': 'كان {was}',
    'Nothing spent from a limit yet.': "لسه ما اتصرفش حاجة من الحدود اللي حددتها.", 'Nothing was spent in this period.': 'مفيش مصروف في الفترة دي.',
    'Say how much a month may take, and see what is left.': 'حدّد الشهر ياخد كام، وشوف فاضل كام.', 'Say what a month may take, and see what is left.': 'حدّد الشهر ياخد كام، وشوف فاضل كام.',
    'How much each category may take': 'كل فئة تاخد كام', 'The plan': 'الخطة', 'Outside the plan': "بره الخطة", 'With {amt} of bills still to pay': 'مع فواتير {amt} لسه ما اتدفعتش', '{paid} paid': 'اتدفع {paid}',
    'The month': 'الشهر', 'The period': 'الفترة', 'What became of it': 'راحت فين', 'Who got it': 'راحت لمين', 'No name': 'من غير اسم', '1 name': 'اسم واحد', '{n} names': '{n} أسماء', 'most on {sa}': 'أكتر يوم {sa}',
    'from {amt} that came in': 'من {amt} دخلوا', 'nothing came in': 'مفيش حاجة دخلت', 'Spent more than came in': 'اتصرف أكتر من اللي دخل',
    # Plan
    'Day by day, income too': 'يوم بيوم، والدخل كمان', 'Then what you owe': 'وبعدين اللي عليك', 'Add a bill': 'ضيف فاتورة', '{n} payments. They are covered.': '{n} دفعات. متغطيين.', 'Your free cash does not cover them.': "الكاش المتاح مش بيغطيهم.", 'Nothing is due': 'مفيش حاجة مستحقة',
    'Nothing before payday': 'مفيش حاجة قبل القبض', 'Next: {name}, {date}.': 'الجاي: {name}، {date}.', 'No bills yet.': 'مفيش فواتير لسه.', 'Due in the next 3 months': 'مستحق في الـ3 شهور الجايين',
    'See what is coming before it comes.': 'اعرف اللي جاي قبل ما ييجي.', 'Add your salary and bills, and see where your cash is heading.': 'ضيف مرتبك وفواتيرك، وشوف فلوسك رايحة على فين.',
    'Add an account first, then your salary and bills.': 'ضيف حساب الأول، وبعده مرتبك وفواتيرك.', 'Cash ahead': 'فلوسك لقدّام', 'on {sa}, after the bills': 'يوم {sa}، بعد الفواتير',
    'Cash and banks, moved by each planned payment and income. Everyday spending is not in it.': 'الكاش والبنوك مع كل دفعة ودخل في الخطة. مصروف كل يوم مش محسوب فيها.',
    'The next {n} months': 'الـ{n} شهور الجايين', 'Runs short': "الكاش مش هيكفي", '{amt} short.': 'ناقص {amt}.', '{amt} short of your plan.': 'ناقص {amt} عن خطتك.', 'emergencies and goals': 'للطوارئ والأهداف', 'by {sa}': 'لحد {sa}',
    '{x} of {n} months': '{x} من {n} شهور', '{n} more goals': '{n} أهداف تانية', 'Nothing is set aside yet.': 'مفيش حاجة محجوزة لسه.',
    'Add {amt}': 'ضيف {amt}', '{left} left of {total} · {used} used': 'فاضل {left} من {total} · اتصرف {used}', 'Last paid {amt}': 'آخر مرة اتدفع {amt}', 'Paid/reconciled': 'اتدفع/اتطابق',
    # Money
    '{amt} invested': '{amt} مستثمرين', 'Also yours': 'ملكك برضه', 'not in Safe to spend': 'مش محسوبة في المتاح للصرف', 'Since {month}': 'من {month}', 'net worth, month by month': 'صافي ثروتك، شهر بشهر',
    'Every payment and transfer': 'كل دفعة وتحويل', 'Everything you have, in one figure.': 'كل اللي عندك في رقم واحد.', 'Nothing invested yet.': 'مفيش استثمارات لسه.',
    # Investments
    'Your mix': 'توزيعك', 'wide ring now, thin ring target': 'العريضة دلوقتي، الرفيعة الهدف', 'on target': 'على الهدف', 'On target': 'على الهدف', '{n}% on target': '{n}٪ على الهدف', '{n}% over': 'زيادة {n}٪', '{n}% under': 'ناقص {n}٪',
    '{n}%, no target': '{n}٪، من غير هدف', '{n}%, target {t}%': '{n}٪، والهدف {t}٪', 'Set targets': 'حدّد أهدافك', 'You have': 'عندك',
    'What you gained': 'كسبت كام', 'since you bought': 'من يوم ما اشتريت', 'What you had gained, end of each month': 'كنت كسبان كام، آخر كل شهر', 'What changed this month?': 'إيه اللي اتغيّر الشهر ده؟', 'What changed?': 'إيه اللي اتغيّر؟',
    'What you hold': 'عندك إيه', 'Everything you hold': 'كل اللي عندك', 'By kind': 'بالنوع', 'By place': 'بالمكان', '{amt} gained': 'كسبت {amt}', 'At your brokers': "عند السماسرة بتوعك", 'with the cash in them': 'مع الكاش اللي فيهم', 'with the cash in it': 'مع الكاش اللي فيها',
    '{amt} in cash': '{amt} كاش', 'No cash in it': 'مفيش كاش فيها', 'No price': 'من غير سعر', 'No change this month yet': 'مفيش تغيير الشهر ده لسه', 'Invested of that': 'اتستثمر منهم',
    'Invest {amt}': 'استثمر {amt}', 'Invest new money': 'استثمر فلوس جديدة', 'Worth on {sa}': 'قيمتها يوم {sa}',
    'Gold, a certificate, shares or a fund: add the first one.': 'دهب، شهادة، أسهم أو صندوق: ضيف أول واحد.', 'See what your savings are worth, and what they gain.': 'اعرف مدخراتك تساوي كام وبتكسب كام.',
    # Lines chosen by a count or a direction
    'On pace': 'على المعدّل', '{amt} more than your usual pace': '{amt} أكتر من معدّلك المعتاد', 'On your usual pace': 'على معدّلك المعتاد', 'less than your usual by now': 'أقل من المعتاد لحد دلوقتي', 'more than your usual by now': 'أكتر من المعتاد لحد دلوقتي',
    'less than your usual month': 'أقل من شهرك المعتاد', 'more than your usual month': 'أكتر من شهرك المعتاد', 'less than this time in {month}': 'أقل من نفس الوقت في {month}', 'more than this time in {month}': 'أكتر من نفس الوقت في {month}',
    'less than in {month}': 'أقل من {month}', 'more than in {month}': 'أكتر من {month}', '1 more category': 'فئة تانية', 'Was left': 'كان باقي', '1 with nothing spent': 'واحدة ما اتصرفش منها', '1 more can wait': 'واحد تاني يقدر يستنى',
    '1 holding': "استثمار واحد", 'Nothing planned': 'مفيش حاجة في الخطة', '1 payment. It is covered.': 'دفعة واحدة. متغطية.', '1 more goal': 'هدف تاني', 'No counterparty': 'من غير اسم',
    '{amt} more is held for others': "وكمان {amt} أمانة لغيرك", 'Your price': 'سعر إنت كتبته', 'Cash, ready to invest': 'كاش جاهز للاستثمار', 'Kept apart': 'على جنب', '{n} of {total} paid': 'اتدفع {n} من {total}',
}
