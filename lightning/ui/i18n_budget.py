"""Egyptian Arabic for the budget that sets itself (owner, 2026-12-26, mockup "One number"). Keys are the exact English
strings; `i18n.py` merges this map into `ARABIC_UI`. Voice: guideline/brand-voice.md."""

BUDGET_AR = {
    # The PC's pages
    'Your budget is ready to keep.': 'ميزانيتك جاهزة.', 'Your budget is getting ready.': 'ميزانيتك بتتجهز.', 'Set your budget once.': 'حدد ميزانيتك مرة واحدة.', 'Your budget renews every month.': 'ميزانيتك بتتجدد كل شهر.',
    '{x} is set.': 'ميزانية {x} جاهزة.', 'A day, for {n} days': 'في اليوم، لمدة {n} يوم', 'A day, for the last day': 'لآخر يوم',
    'Back to {amt} next month': 'هترجع {amt} الشهر الجاي', 'Some amounts are for this month only': 'فيه مبالغ للشهر ده بس', 'Keep it for {month}': 'ثبّتها ل{month}', 'How long': 'لمدة قد إيه',
    'Changed for this month only.': 'اتغيرت للشهر ده بس.', 'Set your budget for every month first.': 'ثبّت ميزانية كل شهر الأول.',
    'Worth a limit': 'تستاهل حد', 'Limit it': 'حط الحد', 'My average': 'متوسطي', 'My {n}-month average': 'متوسطي في {n} شهور', 'Fixed': 'مبلغ ثابت',
    'your average': 'متوسطك', '{n}% of your income': '{n}% من دخلك', 'How the limit is set': 'الحد بيتحسب إزاي', 'Share of your income': 'نسبة من دخلك',
    'EGP a month': 'جنيه في الشهر', 'Every month, once': 'كل شهر، مرة', 'Every month, {n} times': 'كل شهر، {n} مرات',
    'Spent in each of the last three months': 'المصروف في كل شهر من آخر تلات شهور', 'Your limits': 'حدودك', 'Other limits': 'حدود تانية',
    'one shared amount': 'مبلغ واحد مشترك', 'Remove limit': 'شيل الحد', 'See payments': 'شوف المدفوعات', 'Put it back in the budget': 'رجعها للميزانية',
    'Your average counts {amt} of one-time purchases. The fixed amount leaves them out.': 'متوسطك فيه {amt} مشتريات لمرة واحدة. المبلغ الثابت مش بيحسبها.',
    'One amount a month': 'مبلغ واحد في الشهر', 'Your limits stay inside it': 'حدودك بتفضل جواه',
    'Limits and bills': 'الحدود والفواتير', 'Your usual, with no limit': 'المعتاد من غير حد',
    'Your everyday budget': 'ميزانية مصروف الشهر', 'a month, after your bills': 'في الشهر، بعد الفواتير', 'Your month': 'شهرك',
    'How the budget is set': 'الميزانية بتتحسب إزاي', 'My usual': 'زي كل شهر', '% of income': 'نسبة من الدخل', 'Fixed amount': 'مبلغ ثابت',
    'of your income': 'من دخلك', '{pct}% of {amt}, moves with your salary': '{pct}٪ من {amt}، وبتتغير مع مرتبك',
    'One percent less': 'قلّل واحد في المية', 'One percent more': 'زوّد واحد في المية', 'Type your amount': 'اكتب المبلغ', 'Amount a month': 'المبلغ في الشهر',
    'Keep this budget': 'تمام، ثبّتها', 'Left to save': 'يفضل معاك', 'Over your income': 'زيادة عن دخلك', 'Make it {amt}': 'خليها {amt}',
    'How it splits': 'هتتقسم إزاي', 'Your own amount': 'مبلغ انت حددته', 'Your budget is set. It renews every month.': 'الميزانية اتثبّتت، وبتتجدد كل شهر.',
    # The first month
    'Ready on {day}': 'هتبقى جاهزة يوم {day}', 'Lightning learns from your first full month.': 'لايتنينج بيتعلم من أول شهر كامل.', 'Start it on {day}': 'ابدأها يوم {day}',
    'Everyday so far': 'مصروفك لحد دلوقتي', 'Add your salary first': 'اكتب مرتبك الأول', 'Then the budget can follow it.': 'وبعدها الميزانية هتمشي معاه.', 'Add your salary': 'اكتب مرتبك',
    'Lightning splits it after your first full month.': 'هتتقسم بعد أول شهر كامل.',
    # Spending
    'Your budget is ready': 'ميزانيتك جاهزة', '{amt} a month': '{amt} في الشهر', 'What you usually spend, bills apart': 'اللي بتصرفه كل شهر، من غير الفواتير', 'See it': 'شوفها',
    'Set it once. It renews every month.': 'حددها مرة واحدة، وبتتجدد كل شهر.', 'Set my budget': 'حدد ميزانيتي',
    'Let the budget set itself': 'خلي الميزانية تتظبط لوحدها', 'One amount, renewed every month': 'مبلغ واحد، وبيتجدد كل شهر', 'Change budget': 'غيّر الميزانية',
    # One category
    'With the rest': 'مع الباقي', 'Moves when your budget moves': 'بيتغير مع الميزانية', 'My own amount': 'مبلغ أحدده أنا', 'Stays until you change it': 'ثابت لحد ما تغيّره',
    'Kept outside your budget': 'بره الميزانية',
    # The first of the month
    '{month} is set': 'ميزانية {month} جاهزة', '{amt} less than last month': 'أقل من الشهر اللي فات بـ {amt}', '{amt} more than last month': 'أكتر من الشهر اللي فات بـ {amt}',
    'The same as last month': 'زي الشهر اللي فات', 'What moved': 'إيه اللي اتغير', '{name} goes down to {amt}': '{name}: نزلت لـ {amt}', 'You usually spend that now': 'بقيت بتصرف كده في الشهر',
    '{name} wants {amt} more': '{name}: محتاجة {amt} زيادة', 'You usually spend {amt} now': 'بقيت بتصرف {amt} في الشهر', 'Raise to {amt}': 'زوّدها لـ {amt}', 'Keep {amt}': 'خليها {amt}',
    'Limit raised.': 'الحد اتزوّد.', 'Limit kept.': 'الحد فضل زي ما هو.',
    # A big one-time purchase
    'One-time purchases': 'مشتريات لمرة واحدة', 'counted': 'محسوبة', 'left out': 'مش محسوبة', 'Count it': 'احسبها', 'Leave it out': 'متحسبهاش',
    # What a form refuses
    'Add your salary first, then the budget can follow it.': 'اكتب مرتبك الأول، وبعدها الميزانية هتمشي معاه.', 'Enter more than zero.': 'اكتب مبلغ أكبر من صفر.',
    'Choose up to 100% of your income.': 'اختار لحد 100٪ من دخلك.', 'That limit no longer needs an answer.': 'الحد ده مبقاش محتاج رد.',
    'Choose your usual, a share of your income, or a fixed amount.': 'اختار زي كل شهر، أو نسبة من الدخل، أو مبلغ ثابت.', 'Choose how this category is limited.': 'اختار حد الفئة دي.',
}
