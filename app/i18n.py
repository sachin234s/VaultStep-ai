"""Localized plain-language action guides and expandable execution steps (English, Hindi, Kannada)."""

from __future__ import annotations

from typing import Any


def build_fd_execution_steps(
    lang: str,
    bank_name: str,
    principal_fmt: str,
    tenure_label: str,
    rate_pct: float,
    monthly_net_fmt: str,
    maturity_fmt: str,
    is_monthly_payout: bool,
    senior: bool,
    tds_limit_fmt: str,
) -> list[str]:
    """Generate expandable step-by-step booking instructions for a single FD slot."""
    if lang == "hi":
        payout_step = (
            f"2. भुगतान विकल्प (Payout): 'मासिक ब्याज भुगतान (Monthly Non-Cumulative)' चुनें ताकि लगभग {monthly_net_fmt}/माह (कर के बाद) सीधे आपके बचत खाते में आए।"
            if is_monthly_payout
            else f"2. भुगतान विकल्प (Payout): 'परिपक्वता पर संचयी (Cumulative at Maturity)' चुनें ताकि त्रैमासिक चक्रवृद्धि ब्याज जुड़कर {maturity_fmt} बने।"
        )
        return [
            f"1. {bank_name} के मोबाइल ऐप / नेटबैंकिंग या वीडियो KYC से {principal_fmt} की FD '{tenure_label}' ({rate_pct:.2f}% p.a.) अवधि के लिए खोलें।",
            payout_step,
            f"3. परिपक्वता निर्देश: ऑटो-रिन्यू बंद रखें (या ब्याज दर जांच कर नवीनीकरण करें) और नॉमिनी ज़रूर जोड़ें।",
            f"4. कर व सुरक्षा (TDS & DICGC): {'वरिष्ठ नागरिक (60+) स्लैब लागू है; ' if senior else ''}यदि वार्षिक कुल ब्याज {tds_limit_fmt} से कम आय सीमा में है, तो Form 15G/15H जमा करें। प्रति बैंक ₹5,00,000 तक DICGC बीमा सुरक्षित है।",
        ]
    if lang == "kn":
        payout_step = (
            f"2. ಪಾವತಿ ಆಯ್ಕೆ (Payout): ತೆರಿಗೆ ನಂತರ ಸುಮಾರು {monthly_net_fmt}/ತಿಂಗಳು ನಿಮ್ಮ ಉಳಿತಾಯ ಖಾತೆಗೆ ಬರುವಂತೆ 'Monthly Interest Payout (Non-Cumulative)' ಆಯ್ಕೆ ಮಾಡಿ."
            if is_monthly_payout
            else f"2. ಪಾವತಿ ಆಯ್ಕೆ (Payout): ತ್ರೈಮಾಸಿಕ ಚಕ್ರಬಡ್ಡಿ ಸೇರಿ {maturity_fmt} ಆಗುವಂತೆ 'Cumulative (At Maturity)' ಆಯ್ಕೆ ಮಾಡಿ."
        )
        return [
            f"1. {bank_name} ಮೊಬೈಲ್ ಆ್ಯಪ್ / ನೆಟ್‌ಬ್ಯಾಂಕಿಂಗ್ ಅಥವಾ Video KYC ಮೂಲಕ {principal_fmt} ಮೊತ್ತದ FD ಅನ್ನು '{tenure_label}' ({rate_pct:.2f}% p.a.) ಅವಧಿಗೆ ತೆರೆಯಿರಿ.",
            payout_step,
            "3. ಮೆಚ್ಯೂರಿಟಿ ಸೂಚನೆ: 'Auto-Renew' ಬದಲು ಮೆಚ್ಯೂರಿಟಿ ದಿನಾಂಕದಂದು ದರ ಪರಿಶೀಲಿಸಿ ನವೀಕರಿಸುವ ಆಯ್ಕೆ ಇಡಿ ಮತ್ತು ನಾಮಿನಿ ಸೇರಿಸಿ.",
            f"4. ತೆರಿಗೆ ಮತ್ತು DICGC ಸುರಕ್ಷತೆ: {'ಹಿರಿಯ ನಾಗರಿಕರ (60+) ದರ ಅನ್ವಯ; ' if senior else ''}ನಿಮ್ಮ ಒಟ್ಟು ಆದಾಯ ತೆರಿಗೆ ಮಿತಿಯೊಳಗಿದ್ದರೆ Form 15G/15H ನೀಡಿ (ವಾರ್ಷಿಕ ಬಡ್ಡಿ {tds_limit_fmt} ಮೀರಿದರೆ TDS). ಪ್ರತಿ ಬ್ಯಾಂಕ್‌ನಲ್ಲಿ ₹5,00,000 ವರೆಗೆ DICGC ವಿಮೆ ಇದೆ.",
        ]
    # English default
    payout_step = (
        f"2. Select Payout Mode: Choose 'Monthly Interest Payout (Non-Cumulative)' linked to your savings account so ~{monthly_net_fmt}/month (post-tax) credits automatically."
        if is_monthly_payout
        else f"2. Select Payout Mode: Choose 'Cumulative (Reinvest Quarterly)' so interest compounds to ~{maturity_fmt} at maturity."
    )
    return [
        f"1. Open Deposit: Log in to {bank_name} NetBanking/Mobile App (or Video KYC) and book a {principal_fmt} Fixed Deposit for '{tenure_label}' at {rate_pct:.2f}% p.a.",
        payout_step,
        "3. Maturity & Liquidity Rule: Add a nominee and set maturity instruction to 'Credit to Savings Account' (instead of blind auto-renewal) so you can re-lock at peak rates.",
        f"4. Tax & Safety Guardrail: {'Senior citizen rate applied; ' if senior else ''}Keep bank exposure ≤₹5,00,000 (principal + interest) for full DICGC insurance. Submit Form 15G/15H if total taxable income is nil (TDS applies above {tds_limit_fmt}/year).",
    ]


def build_rd_execution_steps(
    lang: str,
    goal_name: str,
    bank_name: str,
    monthly_fmt: str,
    split_fmt_list: list[str],
    cadence_months: int,
    rate_pct: float,
    future_target_fmt: str,
    net_maturity_fmt: str,
) -> list[str]:
    """Generate expandable step-by-step booking instructions for a goal RD allocation."""
    is_split = len(split_fmt_list) == 2
    if lang == "hi":
        open_step = (
            f"1. लचीलेपन के लिए दो समानांतर RD खोलें: {bank_name} में {split_fmt_list[0]}/माह और {split_fmt_list[1]}/माह ({cadence_months} माह, {rate_pct:.2f}% p.a.) ताकि आपात स्थिति में केवल एक RD तोड़नी पड़े।"
            if is_split
            else f"1. {bank_name} में {monthly_fmt}/माह की {cadence_months} माह की RD ({rate_pct:.2f}% p.a.) खोलें।"
        )
        return [
            open_step,
            f"2. ऑटो-डेबिट (Standing Instruction): वेतन आने के 2–3 दिन बाद (जैसे हर महीने की 3–5 तारीख) ऑटो-डेबिट सेट करें ताकि कोई किस्त न छूटे और पेनल्टी न लगे।",
            f"3. लक्ष्य प्राप्ति ({goal_name}): {cadence_months} महीने पूरे होने पर कर के बाद लगभग {net_maturity_fmt} मिलेगा (मुद्रास्फीति-समायोजित लक्ष्य: {future_target_fmt})।",
            "4. यदि यात्रा/खरीदारी की तारीख परिपक्वता के बाद है, तो पैसे को 3% बचत खाते में छोड़ने के बजाय शॉर्ट-टर्म FD/स्वीप में रखें।",
        ]
    if lang == "kn":
        open_step = (
            f"1. ತುರ್ತು ಹಣದ ಅನುಕೂಲಕ್ಕಾಗಿ {bank_name} ನಲ್ಲಿ ಎರಡು ಪ್ರತ್ಯೇಕ RD ತೆರೆಯಿರಿ: {split_fmt_list[0]}/ತಿಂಗಳು ಮತ್ತು {split_fmt_list[1]}/ತಿಂಗಳು ({cadence_months} ತಿಂಗಳು, {rate_pct:.2f}% p.a.) — ತುರ್ತು ಬಂದರೆ ಒಂದನ್ನು ಮಾತ್ರ ಮುರಿಯಬಹುದು."
            if is_split
            else f"1. {bank_name} ನಲ್ಲಿ ತಿಂಗಳಿಗೆ {monthly_fmt} ರಂತೆ {cadence_months} ತಿಂಗಳ RD ({rate_pct:.2f}% p.a.) ತೆರೆಯಿರಿ."
        )
        return [
            open_step,
            "2. ಆಟೋ-ಡೆಬಿಟ್ ಸೆಟ್ ಮಾಡಿ: ಸಂಬಳ ಬಂದ 2–3 ದಿನಗಳ ನಂತರ (ಪ್ರತಿ ತಿಂಗಳ 3–5 ನೇ ತಾರೀಖು) ಸ್ವಯಂ-ಕಡಿತ (Standing Instruction) ಹಾಕಿ, ದಂಡ ತಪ್ಪಿಸಿ.",
            f"3. ಗುರಿ ಸಾಧನೆ ({goal_name}): {cadence_months} ತಿಂಗಳ ನಂತರ ತೆರಿಗೆ ಕಳೆದು ಸುಮಾರು {net_maturity_fmt} ಕೈಗೆ ಸಿಗುತ್ತದೆ (ಗುರಿ ಮೊತ್ತ: {future_target_fmt}).",
            "4. ಮೆಚ್ಯೂರಿಟಿ ನಂತರ ಖರ್ಚು ಮಾಡಲು ಇನ್ನೂ ಸಮಯವಿದ್ದರೆ, ಹಣವನ್ನು 3% ಉಳಿತಾಯ ಖಾತೆಯಲ್ಲಿ ಬಿಡದೆ ಶಾರ್ಟ್-ಟರ್ಮ್ FD ಗೆ ವರ್ಗಾಯಿಸಿ.",
        ]
    # English default
    open_step = (
        f"1. Open Split RDs for Liquidity: Book two parallel RDs at {bank_name} — {split_fmt_list[0]}/mo and {split_fmt_list[1]}/mo for {cadence_months} months ({rate_pct:.2f}% p.a.) so an unexpected expense only breaks one deposit."
        if is_split
        else f"1. Open Goal RD: Book one dedicated {monthly_fmt}/mo Recurring Deposit at {bank_name} for {cadence_months} months at {rate_pct:.2f}% p.a."
    )
    return [
        open_step,
        "2. Set Salary-Day Auto-Debit: Schedule the Standing Instruction 2–3 days after your salary date (e.g., 3rd–5th of every month) to avoid missed-installment penalties.",
        f"3. Goal Fulfillment ({goal_name}): At month {cadence_months}, expected post-tax payout is {net_maturity_fmt}, meeting your inflation-adjusted target of {future_target_fmt}.",
        "4. Post-Maturity Bridge: If your purchase/trip is a few weeks after maturity, sweep proceeds into a short-term 30–90 day FD rather than leaving cash idle at ~3% savings interest.",
    ]


def build_action_guide(strategy: dict[str, Any], lang: str, fmt_fn) -> dict[str, Any]:
    """Produce an average-user-friendly step-by-step playbook explaining how the plan is achieved."""
    mode = strategy["mode"]
    s = strategy["summary"]

    if mode == "lump_sum":
        core_items = [i for i in strategy["instruments"] if i["monthly_net_income_inr"] > 0]
        ladder_items = [i for i in strategy["instruments"] if i["monthly_net_income_inr"] == 0]
        core_total = sum(i["principal_inr"] for i in core_items)
        ladder_total = sum(i["principal_inr"] for i in ladder_items)

        if lang == "hi":
            steps = [
                f"चरण 1 — मासिक आय आधार बनाएँ: {fmt_fn(core_total)} को {len(core_items)} बैंक FD में बाँटें (हर बैंक में ₹4.5L तक ताकि DICGC ₹5L बीमा सुरक्षित रहे) और 'Monthly Payout' चुनें। इससे हर महीने {fmt_fn(s['monthly_net_income_inr'])} कर के बाद मिलेगा।",
                f"चरण 2 — आपातकालीन व विकास सीढ़ी (Ladder): शेष {fmt_fn(ladder_total)} को अलग-अलग अवधि ({', '.join(i['tenure_label'] for i in ladder_items) or '1Y-2Y'}) की संचयी FD में रखें। जरूरत पड़ने पर केवल एक FD तोड़ें, पूरी राशि पर ब्याज नहीं टूटेगा।",
                f"चरण 3 — टैक्स व नवीनीकरण: आपकी {s['tax_slab_pct']}% टैक्स स्लैब और RBI नीति ({strategy['policy']['label']}) के अनुसार अवधि चुनी गई है। परिपक्वता पर दरें देखकर ही रिन्यू करें।",
            ]
            if strategy.get("rd_sweep"):
                rd = strategy["rd_sweep"]
                steps.append(
                    f"चरण 4 — अतिरिक्त ब्याज से RD: बचे हुए {fmt_fn(rd['monthly_installment_inr'])}/माह को {rd['bank_name']} की 1-वर्षीय RD ({rd['rate_pct']:.2f}%) में लगाएँ ताकि साल के अंत में {fmt_fn(rd['net_maturity_inr'])} अलग से बनें।"
                )
            return {
                "title": "यह निवेश योजना कैसे काम करती है (आसान चरण)",
                "intro": f"आपकी {fmt_fn(s['corpus_inr'])} राशि को एक ही FD में बंद करने के बजाय सुरक्षित आय और नकदी (liquidity) में बाँटा गया है:",
                "steps": steps,
            }

        if lang == "kn":
            steps = [
                f"ಹಂತ 1 — ನಿರಂತರ ಮಾಸಿಕ ಆದಾಯ: {fmt_fn(core_total)} ಮೊತ್ತವನ್ನು {len(core_items)} ಬ್ಯಾಂಕ್ FD ಗಳಲ್ಲಿ (ಪ್ರತಿ ಬ್ಯಾಂಕ್‌ಗೆ ₹4.5L ಒಳಗೆ DICGC ಸುರಕ್ಷತೆಯೊಂದಿಗೆ) 'Monthly Payout' ಆಯ್ಕೆಯೊಂದಿಗೆ ಇಡಿ. ಇದರಿಂದ ಪ್ರತಿ ತಿಂಗಳು ತೆರಿಗೆ ಕಳೆದು {fmt_fn(s['monthly_net_income_inr'])} ಸಿಗುತ್ತದೆ.",
                f"ಹಂತ 2 — ತುರ್ತು ನಗದು ಲ್ಯಾಡರ್ (Ladder): ಉಳಿದ {fmt_fn(ladder_total)} ಅನ್ನು ಬೇರೆ ಬೇರೆ ಅವಧಿಯ ({', '.join(i['tenure_label'] for i in ladder_items) or '1Y-2Y'}) Cumulative FD ಗಳಲ್ಲಿ ಹೂಡಿಕೆ ಮಾಡಿ. ತುರ್ತು ಬಂದರೆ ಒಂದೇ FD ಮುರಿಯಬಹುದು.",
                f"ಹಂತ 3 — ತೆರಿಗೆ ಮತ್ತು RBI ನೀತಿ: ನಿಮ್ಮ {s['tax_slab_pct']}% ತೆರಿಗೆ ಸ್ಲ್ಯಾಬ್ ಹಾಗೂ '{strategy['policy']['label']}' ಆಧರಿಸಿ ಅವಧಿ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ.",
            ]
            if strategy.get("rd_sweep"):
                rd = strategy["rd_sweep"]
                steps.append(
                    f"ಹಂತ 4 — ಉಳಿದ ಬಡ್ಡಿಯಿಂದ RD: ತಿಂಗಳಿಗೆ {fmt_fn(rd['monthly_installment_inr'])} ಅನ್ನು {rd['bank_name']} ನ 1-ವರ್ಷದ RD ({rd['rate_pct']:.2f}%) ನಲ್ಲಿ ತೊಡಗಿಸಿದರೆ ವರ್ಷದ ಕೊನೆಗೆ {fmt_fn(rd['net_maturity_inr'])} ಹೆಚ್ಚುವರಿ ನಿಧಿ ಸಿಗುತ್ತದೆ."
                )
            return {
                "title": "ಈ ಹೂಡಿಕೆ ಯೋಜನೆ ಹೇಗೆ ಕಾರ್ಯನಿರ್ವಹಿಸುತ್ತದೆ (ಸರಳ ಹಂತಗಳು)",
                "intro": f"ನಿಮ್ಮ {fmt_fn(s['corpus_inr'])} ಹಣವನ್ನು ಒಂದೇ FD ಯಲ್ಲಿ ಕಟ್ಟಿಹಾಕದೆ ಮಾಸಿಕ ಆದಾಯ ಮತ್ತು ತುರ್ತು ಲಭ್ಯತೆಗೆ ವಿಭಜಿಸಲಾಗಿದೆ:",
                "steps": steps,
            }

        # English
        steps = [
            f"Step 1 — Lock Your Monthly Income Engine: Split {fmt_fn(core_total)} across {len(core_items)} Monthly-Payout FD(s) (capped ≤₹4.5L per bank so principal + interest stays under the ₹5,00,000 DICGC insurance limit). This pays {fmt_fn(s['monthly_net_income_inr'])}/month after {s['tax_slab_pct']}% tax directly into your savings account.",
            f"Step 2 — Build a Staggered Emergency & Growth Ladder: Keep the remaining {fmt_fn(ladder_total)} in cumulative FDs ({', '.join(i['tenure_label'] for i in ladder_items) or '1Y–2Y'}). Because they mature at different dates, you get periodic liquidity without breaking your entire corpus.",
            f"Step 3 — Follow RBI Rate-Cycle Timing ({strategy['policy']['label']}): {strategy['policy']['strategy_bias']}",
        ]
        if strategy.get("rd_sweep"):
            rd = strategy["rd_sweep"]
            steps.append(
                f"Step 4 — Compound Spare Interest via RD: Auto-sweep {fmt_fn(rd['monthly_installment_inr'])}/mo of unused interest into a 12-month RD at {rd['bank_name']} ({rd['rate_pct']:.2f}%) to accumulate an extra {fmt_fn(rd['net_maturity_inr'])} net."
            )
        return {
            "title": "How This Plan Actually Achieves Your Goal (Plain-English Walkthrough)",
            "intro": f"Instead of locking all {fmt_fn(s['corpus_inr'])} in one deposit, your money is split into an income engine + staggered liquidity ladder:",
            "steps": steps,
        }

    # Mode B: Monthly Increment & Multi-Goal Sinking Funds
    allocs = strategy["goal_allocations"]
    goal_phrases_en = "; ".join(
        f"{fmt_fn(a['monthly_rd_required_inr'])}/mo into {a['bank_name']} ({a['cadence_years']}Y RD @ {a['rd_rate_pct']:.2f}%) for {a['goal_name']}"
        for a in allocs
    )
    goal_phrases_hi = "; ".join(
        f"{a['goal_name']} के लिए {a['bank_name']} में {fmt_fn(a['monthly_rd_required_inr'])}/माह ({a['cadence_years']} वर्ष की RD @ {a['rd_rate_pct']:.2f}%)"
        for a in allocs
    )
    goal_phrases_kn = "; ".join(
        f"{a['goal_name']} ಗಾಗಿ {a['bank_name']} ನಲ್ಲಿ ತಿಂಗಳಿಗೆ {fmt_fn(a['monthly_rd_required_inr'])} ({a['cadence_years']} ವರ್ಷದ RD @ {a['rd_rate_pct']:.2f}%)"
        for a in allocs
    )

    surplus_alloc = strategy.get("surplus_allocation")
    surplus_en = (
        f"; plus {fmt_fn(surplus_alloc['monthly_rd_required_inr'])}/mo into {surplus_alloc['bank_name']} (1Y Wealth & Emergency Buffer RD @ {surplus_alloc['rd_rate_pct']:.2f}%) — 100% of {fmt_fn(s['year1_monthly_savings_inr'])}/mo deployed"
        if surplus_alloc
        else ""
    )
    surplus_hi = (
        f"; साथ ही शेष {fmt_fn(surplus_alloc['monthly_rd_required_inr'])}/माह {surplus_alloc['bank_name']} में (1Y वेल्थ व आपातकालीन RD @ {surplus_alloc['rd_rate_pct']:.2f}%) — कुल {fmt_fn(s['year1_monthly_savings_inr'])}/माह 100% निवेशित"
        if surplus_alloc
        else ""
    )
    surplus_kn = (
        f"; ಜೊತೆಗೆ ಉಳಿದ {fmt_fn(surplus_alloc['monthly_rd_required_inr'])}/ತಿಂಗಳು {surplus_alloc['bank_name']} ನಲ್ಲಿ (1Y ವೆಲ್ತ್ ಮತ್ತು ತುರ್ತು RD @ {surplus_alloc['rd_rate_pct']:.2f}%) — ಒಟ್ಟು {fmt_fn(s['year1_monthly_savings_inr'])}/ತಿಂಗಳು 100% ಹೂಡಿಕೆ"
        if surplus_alloc
        else ""
    )

    if lang == "hi":
        steps = [
            f"चरण 1 — पूरी {fmt_fn(s['year1_monthly_savings_inr'])}/माह बचत को वेतन के दिन बाँटें: {fmt_fn(s['total_monthly_goal_rd_inr'])}/माह लक्ष्यों के लिए ({goal_phrases_hi}){surplus_hi}।",
            f"चरण 2 — कर और महंगाई का ध्यान: हर RD राशि पहले से ही आपकी {s['tax_slab_pct']}% टैक्स स्लैब और भविष्य की महंगाई जोड़कर निकाली गई है, ताकि लक्ष्य वर्ष में कम पैसे न पड़ें।",
            f"चरण 3 — वार्षिक वेतन वृद्धि (Step-Up {s['annual_step_up_pct']:.0f}%): हर साल आय बढ़ने पर लक्ष्य RD वहीं रहेगी और बचा हुआ अतिरिक्त पैसा ({fmt_fn(s['year1_surplus_inr'])}/माह से शुरू) वेल्थ FD/RD में जुड़कर 5 साल में ~{fmt_fn(s['projected_5yr_surplus_corpus_inr'])} बनाएगा।",
            "चरण 4 — हर लक्ष्य की परिपक्वता पर: पैसे से अपना लक्ष्य (यात्रा/आभूषण) पूरा करें और उसी मासिक किस्त से अगले चक्र की नई RD तुरंत शुरू कर दें।",
        ]
        return {
            "title": "यह मासिक व स्टेप-अप योजना कैसे काम करती है (आसान चरण)",
            "intro": "एक ही बचत से हर साल यात्रा और हर कुछ साल में आभूषण जैसे अलग-अलग समय के लक्ष्य बिना कर्ज लिए पूरे होंगे:",
            "steps": steps,
        }

    if lang == "kn":
        steps = [
            f"ಹಂತ 1 — ಸಂಪೂರ್ಣ {fmt_fn(s['year1_monthly_savings_inr'])}/ತಿಂಗಳು ಉಳಿತಾಯವನ್ನು ಸಂಬಳದ ದಿನ ಹಂಚಿ: ಗುರಿಗಳಿಗಾಗಿ {fmt_fn(s['total_monthly_goal_rd_inr'])}/ತಿಂಗಳು ({goal_phrases_kn}){surplus_kn}.",
            f"ಹಂತ 2 — ಹಣದುಬ್ಬರ ಮತ್ತು ತೆರಿಗೆ ಲೆಕ್ಕಾಚಾರ: ನಿಮ್ಮ {s['tax_slab_pct']}% ತೆರಿಗೆ ಮತ್ತು ಭವಿಷ್ಯದ ಬೆಲೆ ಏರಿಕೆ ಸೇರಿಸಿ ನಿಖರ ಮೊತ್ತ ಲೆಕ್ಕಹಾಕಲಾಗಿದೆ — ಗುರಿ ಸಮಯದಲ್ಲಿ ಹಣ ಕಡಿಮೆಯಾಗುವುದಿಲ್ಲ.",
            f"ಹಂತ 3 — ವಾರ್ಷಿಕ ವೇತನ ಹೆಚ್ಚಳ (Step-Up {s['annual_step_up_pct']:.0f}%): ಪ್ರತಿ ವರ್ಷ ಉಳಿತಾಯ ಹೆಚ್ಚಾದಂತೆ ಹೆಚ್ಚುವರಿ ಹಣ ({fmt_fn(s['year1_surplus_inr'])}/ತಿಂಗಳಿಂದ ಪ್ರಾರಂಭ) ವೆಲ್ತ್ RD/FD ಗೆ ಸೇರಿ 5 ವರ್ಷದಲ್ಲಿ ~{fmt_fn(s['projected_5yr_surplus_corpus_inr'])} ನಿರ್ಮಿಸುತ್ತದೆ.",
            "ಹಂತ 4 — ಗುರಿ ಮೆಚ್ಯೂರಿಟಿ ಆದಾಗ: ಆ ಮೊತ್ತದಿಂದ ನಿಮ್ಮ ಪ್ರವಾಸ/ಚಿನ್ನ ಖರೀದಿಸಿ, ಅದೇ ತಿಂಗಳ ಕಂತಿನೊಂದಿಗೆ ಮುಂದಿನ ಆವರ್ತನದ ಹೊಸ RD ಆರಂಭಿಸಿ.",
        ]
        return {
            "title": "ಈ ಮಾಸಿಕ ಮತ್ತು ಸ್ಟೆಪ್-ಅಪ್ ಯೋಜನೆ ಹೇಗೆ ಕೆಲಸ ಮಾಡುತ್ತದೆ (ಸರಳ ಹಂತಗಳು)",
            "intro": "ಒಂದೇ ತಿಂಗಳ ಉಳಿತಾಯದಿಂದ ವಾರ್ಷಿಕ ಪ್ರವಾಸ ಮತ್ತು ಬಹು-ವರ್ಷದ ಚಿನ್ನಾಭರಣ ಗುರಿಗಳನ್ನು ಸಾಲವಿಲ್ಲದೆ ಸಾಧಿಸುವ ವಿಧಾನ:",
            "steps": steps,
        }

    steps = [
        f"Step 1 — Allocate 100% of Your {fmt_fn(s['year1_monthly_savings_inr'])}/mo on Salary Day: Route {fmt_fn(s['total_monthly_goal_rd_inr'])}/mo across your dedicated goal RDs ({goal_phrases_en}){surplus_en}.",
        f"Step 2 — Inflation & Post-Tax Protected: Each monthly RD installment is already grossed up for your {s['tax_slab_pct']}% tax slab and goal inflation—so your net cash in hand matches the future purchase price.",
        f"Step 3 — Put Your {s['annual_step_up_pct']:.0f}% Annual Increment to Work: Keep goal RDs steady while routing your Year-1 surplus ({fmt_fn(s['year1_surplus_inr'])}/mo) plus every annual raise into a Wealth-Builder RD/FD (~{fmt_fn(s['projected_5yr_surplus_corpus_inr'])} net in 5 years).",
        "Step 4 — Roll Over After Every Milestone: When a 1Y Travel RD or 3Y Jewellery RD matures, spend it on your goal guilt-free and immediately restart the next cycle's RD.",
    ]
    return {
        "title": "How This Monthly Increment Plan Works (Plain-English Walkthrough)",
        "intro": "Instead of dipping into emergency savings or taking loans for travel and jewellery, each goal gets its own automated sinking fund:",
        "steps": steps,
    }
