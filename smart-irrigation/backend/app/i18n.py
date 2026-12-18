"""Messages the platform writes for farmers, in French, Arabic and English.

The engine and the anomaly rules store language-neutral codes with their
parameters (``{"code": "crop_stage", "params": {...}}``); the API and the
SMS / WhatsApp notifications render them in the reader's language. Stored
English text stays the fallback for codes without a template.
"""

from __future__ import annotations

import string
from typing import Any

LANGUAGES = ("fr", "ar", "en")
DEFAULT_LANGUAGE = "fr"


def pick_language(accept_language: str | None, fallback: str = DEFAULT_LANGUAGE) -> str:
    """First supported language of an Accept-Language header (q-values ignored: order is enough here)."""
    if accept_language:
        for part in accept_language.split(","):
            tag = part.split(";")[0].strip().lower()[:2]
            if tag in LANGUAGES:
                return tag
    return fallback if fallback in LANGUAGES else DEFAULT_LANGUAGE


class _Formatter(string.Formatter):
    """Format numbers with the decimal comma used in French and Moroccan Arabic."""

    def __init__(self, lang: str) -> None:
        self.lang = lang

    def format_field(self, value: Any, format_spec: str) -> str:
        if isinstance(value, dict) and "code" in value:  # nested message, e.g. the error inside "auto_failed"
            return render(value, self.lang)
        out = super().format_field(value, format_spec)
        if self.lang in ("fr", "ar") and isinstance(value, float):
            out = out.replace(".", ",")
        return out


# ---- words used inside messages --------------------------------------------

STAGES = {
    "initial": {"fr": "initiale", "ar": "البداية", "en": "initial"},
    "development": {"fr": "développement", "ar": "النمو", "en": "development"},
    "mid_season": {"fr": "pleine production", "ar": "منتصف الموسم", "en": "mid-season"},
    "late_season": {"fr": "fin de cycle", "ar": "نهاية الموسم", "en": "late season"},
    "harvest_complete": {"fr": "récolte terminée", "ar": "انتهاء الجني", "en": "harvest complete"},
}

CROPS = {
    "tomato": {"fr": "tomate", "ar": "الطماطم", "en": "tomato"},
    "cucumber": {"fr": "concombre", "ar": "الخيار", "en": "cucumber"},
    "pepper": {"fr": "poivron", "ar": "الفلفل", "en": "pepper"},
    "strawberry": {"fr": "fraise", "ar": "الفراولة", "en": "strawberry"},
}

SEVERITIES = {
    "critical": {"fr": "CRITIQUE", "ar": "حرج", "en": "CRITICAL"},
    "warning": {"fr": "Attention", "ar": "تنبيه", "en": "Warning"},
    "info": {"fr": "Info", "ar": "معلومة", "en": "Info"},
}


def word(table: dict, key: str | None, lang: str) -> str:
    if key is None:
        return "—"
    return table.get(key, {}).get(lang) or key.replace("_", " ")


# ---- templates -------------------------------------------------------------

T: dict[str, dict[str, str]] = {
    # recommendation reasons and warnings
    "climate_et0": {
        "fr": "Air de la serre entre {t_min:.1f} et {t_max:.1f} °C sur 24 h → ET0 {et0:.2f} mm/jour.",
        "ar": "هواء البيت المحمي بين {t_min:.1f} و{t_max:.1f} °م خلال 24 ساعة ← ET0 {et0:.2f} مم/يوم.",
        "en": "Greenhouse air {t_min:.1f}–{t_max:.1f} °C over 24 h → ET0 {et0:.2f} mm/day.",
    },
    "no_climate": {
        "fr": "Aucune température de l’air sur les dernières 24 h : ET0 estimée par une valeur par défaut.",
        "ar": "لا توجد قياسات لحرارة الهواء خلال آخر 24 ساعة: تم تقدير ET0 بقيمة افتراضية.",
        "en": "No air temperature data in the last 24 h; ET0 estimated from a default value.",
    },
    "outdoor_et0": {
        "fr": "Pas de température de l’air dans la serre : ET0 estimée depuis la météo extérieure "
              "({outdoor:.2f} mm/jour) × facteur serre {factor:.2f} = {et0:.2f} mm/jour.",
        "ar": "لا توجد حرارة هواء داخل البيت المحمي: تم تقدير ET0 من الطقس الخارجي "
              "({outdoor:.2f} مم/يوم) × معامل البيت {factor:.2f} = {et0:.2f} مم/يوم.",
        "en": "No greenhouse air temperature: ET0 estimated from outside weather ({outdoor:.2f} mm/day) "
              "× greenhouse factor {factor:.2f} = {et0:.2f} mm/day.",
    },
    "crop_stage": {
        "fr": "Stade {stage} (jour {day}), Kc {kc:.2f} → ETc {etc:.2f} mm/jour.",
        "ar": "مرحلة {stage} (اليوم {day})، Kc {kc:.2f} ← ETc {etc:.2f} مم/يوم.",
        "en": "Crop stage {stage} (day {day}), Kc {kc:.2f} → ETc {etc:.2f} mm/day.",
    },
    "above_fc": {
        "fr": "Humidité du sol {moisture:.1f} % au-dessus de la capacité au champ ({fc:.0f} %) : "
              "risque d’asphyxie racinaire et de lessivage des engrais.",
        "ar": "رطوبة التربة {moisture:.1f}% أعلى من السعة الحقلية ({fc:.0f}%): خطر اختناق الجذور وغسل الأسمدة.",
        "en": "Soil moisture {moisture:.1f}% is above field capacity ({fc:.0f}%): "
              "risk of waterlogging and nutrient leaching.",
    },
    "root_zone": {
        "fr": "Zone racinaire à {moisture:.1f} % d’humidité (capacité au champ {fc:.0f} %, point de flétrissement "
              "{wp:.0f} %) → déficit {depletion:.1f} mm sur {taw:.1f} mm disponibles.",
        "ar": "رطوبة منطقة الجذور {moisture:.1f}% (السعة الحقلية {fc:.0f}%، نقطة الذبول {wp:.0f}%) "
              "← عجز {depletion:.1f} مم من أصل {taw:.1f} مم متاحة.",
        "en": "Root zone at {moisture:.1f}% moisture (field capacity {fc:.0f}%, wilting point {wp:.0f}%) "
              "→ depletion {depletion:.1f} of {taw:.1f} mm available.",
    },
    "no_moisture": {
        "fr": "Pas de mesure récente d’humidité du sol : déficit estimé à partir de l’ETc depuis la dernière irrigation.",
        "ar": "لا يوجد قياس حديث لرطوبة التربة: تم تقدير العجز من ETc منذ آخر سقي.",
        "en": "No recent soil-moisture reading: depletion estimated from ETc since the last irrigation.",
    },
    "stress": {
        "fr": "Le déficit a dépassé le seuil de stress (RAW {raw:.1f} mm) : la culture manque d’eau.",
        "ar": "تجاوز العجز عتبة الإجهاد (RAW {raw:.1f} مم): المحصول يعاني من نقص الماء.",
        "en": "Depletion has passed the stress threshold (RAW {raw:.1f} mm): crop is water-stressed.",
    },
    "trigger_reached": {
        "fr": "Le déficit a atteint le seuil d’irrigation ({trigger:.1f} mm, {trigger_pct:.0f} % de l’eau "
              "disponible) : irriguer maintenant.",
        "ar": "بلغ العجز عتبة السقي ({trigger:.1f} مم، {trigger_pct:.0f}% من الماء المتاح): يجب السقي الآن.",
        "en": "Depletion reached the irrigation trigger ({trigger:.1f} mm, {trigger_pct:.0f}% of available water): "
              "irrigate now.",
    },
    "hours_until": {
        "fr": "À la demande actuelle, le seuil d’irrigation sera atteint dans environ {hours:.1f} h.",
        "ar": "بوتيرة الاستهلاك الحالية، ستُبلغ عتبة السقي بعد حوالي {hours:.1f} ساعة.",
        "en": "At the current demand the irrigation threshold is reached in about {hours:.1f} h.",
    },
    "hold_no_response": {
        "fr": "La zone a été irriguée il y a moins d’une heure sans hausse de l’humidité du sol : vérifier "
              "goutteurs, vanne et position des sondes avant d’irriguer à nouveau.",
        "ar": "سُقيت المنطقة منذ أقل من ساعة دون ارتفاع في رطوبة التربة: تحقق من المنقطات والصمام "
              "وموضع الحساسات قبل السقي من جديد.",
        "en": "Zone was irrigated less than an hour ago but soil moisture did not rise: check emitters, valve and "
              "sensor placement before irrigating again.",
    },
    "ec_high": {
        "fr": "CE de la zone racinaire {ec:.2f} dS/m au-dessus du seuil de la {crop} ({threshold:.1f} dS/m, perte "
              "de rendement potentielle ≈ {loss:.0f} %) : fraction de lessivage portée à {lr_pct:.0f} %.",
        "ar": "الملوحة (EC) في منطقة الجذور {ec:.2f} dS/m أعلى من عتبة {crop} ({threshold:.1f} dS/m، خسارة "
              "محتملة في المردود ≈ {loss:.0f}%): رُفعت نسبة غسل الأملاح إلى {lr_pct:.0f}%.",
        "en": "Root-zone EC {ec:.2f} dS/m exceeds the {crop} threshold of {threshold:.1f} dS/m "
              "(≈{loss:.0f}% potential yield loss): leaching fraction raised to {lr_pct:.0f}%.",
    },
    "leaching": {
        "fr": "Fraction de lessivage de {lr_pct:.0f} % ajoutée pour maîtriser les sels.",
        "ar": "أضيفت نسبة {lr_pct:.0f}% لغسل الأملاح.",
        "en": "Leaching fraction {lr_pct:.0f}% added to control salts.",
    },
    "apply": {
        "fr": "Apporter {gross:.1f} mm ({volume:.0f} L), soit environ {duration:.0f} min à {flow:.0f} L/h de débit.",
        "ar": "إضافة {gross:.1f} مم ({volume:.0f} لتر)، أي حوالي {duration:.0f} دقيقة بتدفق {flow:.0f} لتر/ساعة.",
        "en": "Apply {gross:.1f} mm ({volume:.0f} L) — about {duration:.0f} min at {flow:.0f} L/h system flow.",
    },
    "pulses": {
        "fr": "Fractionner en {pulses} apports de {duration:.0f} min ({volume:.0f} L) pour garder l’eau dans la "
              "zone racinaire ; l’apport suivant est proposé une fois celui-ci infiltré.",
        "ar": "تقسيم السقي إلى {pulses} دفعات من {duration:.0f} دقيقة ({volume:.0f} لتر) لإبقاء الماء في منطقة "
              "الجذور؛ تُقترح الدفعة التالية بعد تسرب هذه.",
        "en": "Split into {pulses} pulses of {duration:.0f} min ({volume:.0f} L) so water stays in the root zone "
              "instead of draining below it; the next pulse is proposed once this one has soaked in.",
    },
    "no_emitter_flow": {
        "fr": "Aucun débit de goutteurs configuré pour la zone : la durée d’irrigation ne peut pas être calculée.",
        "ar": "لم يُضبط تدفق المنقطات لهذه المنطقة: لا يمكن حساب مدة السقي.",
        "en": "Zone has no emitter flow configured: irrigation duration cannot be computed.",
    },
    "auto_failed": {
        "fr": "Mode automatique : {error}",
        "ar": "الوضع التلقائي: {error}",
        "en": "Auto mode: {error}",
    },
    # irrigation errors
    "no_valve": {
        "fr": "La zone « {zone} » n’a pas de vanne configurée.",
        "ar": "لا يوجد صمام مضبوط للمنطقة «{zone}».",
        "en": "Zone '{zone}' has no valve configured",
    },
    "duration_limit": {
        "fr": "La durée est limitée à {max} minutes par irrigation.",
        "ar": "المدة محدودة في {max} دقيقة لكل سقي.",
        "en": "Duration is limited to {max} minutes per irrigation",
    },
    "already_irrigating": {
        "fr": "La zone « {zone} » est déjà en cours d’irrigation.",
        "ar": "المنطقة «{zone}» قيد السقي حاليا.",
        "en": "Zone '{zone}' is already being irrigated",
    },
    "daily_limit": {
        "fr": "Le plafond journalier de « {zone} » serait dépassé ({used:.0f} L utilisés + {planned:.0f} L > "
              "{limit:.0f} L).",
        "ar": "سيتم تجاوز الحد اليومي للمنطقة «{zone}» ({used:.0f} لتر مستعملة + {planned:.0f} لتر > {limit:.0f} لتر).",
        "en": "Daily limit for '{zone}' would be exceeded ({used:.0f} L used + {planned:.0f} L > {limit:.0f} L)",
    },
    "not_irrigating": {
        "fr": "La zone « {zone} » n’est pas en cours d’irrigation.",
        "ar": "المنطقة «{zone}» ليست قيد السقي.",
        "en": "Zone '{zone}' is not being irrigated",
    },
    # alerts (code = alert kind)
    "leak": {
        "fr": "De l’eau circule ({flow_lpm:.1f} L/min) alors que la vanne de la zone est fermée : fuite probable "
              "ou vanne qui ne ferme pas.",
        "ar": "الماء يتدفق ({flow_lpm:.1f} لتر/دقيقة) والصمام مغلق: تسرب محتمل أو صمام لا يُغلق.",
        "en": "Water is flowing ({flow_lpm:.1f} L/min) while the zone valve is closed: probable leak or valve that "
              "does not close.",
    },
    "high_flow": {
        "fr": "Débit {flow_lpm:.1f} L/min, soit {ratio_pct:.0f} % des {expected_lpm:.1f} L/min attendus : rupture "
              "de conduite, rampe débranchée ou goutteurs manquants possibles.",
        "ar": "التدفق {flow_lpm:.1f} لتر/دقيقة، أي {ratio_pct:.0f}% من {expected_lpm:.1f} لتر/دقيقة المتوقعة: "
              "احتمال انفجار أنبوب أو انفصال خط أو نقص في المنقطات.",
        "en": "Flow {flow_lpm:.1f} L/min is {ratio_pct:.0f}% of the expected {expected_lpm:.1f} L/min: possible burst "
              "pipe, disconnected lateral or missing emitters.",
    },
    "blocked_emitters": {
        "fr": "Débit {flow_lpm:.1f} L/min, seulement {ratio_pct:.0f} % de l’attendu avec une pression normale : "
              "goutteurs ou filtres probablement colmatés.",
        "ar": "التدفق {flow_lpm:.1f} لتر/دقيقة، فقط {ratio_pct:.0f}% من المتوقع مع ضغط عادي: "
              "المنقطات أو المصافي مسدودة على الأرجح.",
        "en": "Flow {flow_lpm:.1f} L/min is only {ratio_pct:.0f}% of expected with normal pressure: emitters or "
              "filters are probably clogged.",
    },
    "low_flow": {
        "fr": "Débit {flow_lpm:.1f} L/min, seulement {ratio_pct:.0f} % de l’attendu, et pression basse : vérifier "
              "la pompe, le filtre principal et l’alimentation.",
        "ar": "التدفق {flow_lpm:.1f} لتر/دقيقة، فقط {ratio_pct:.0f}% من المتوقع، والضغط منخفض: تحقق من المضخة "
              "والمصفاة الرئيسية والتزويد.",
        "en": "Flow {flow_lpm:.1f} L/min is only {ratio_pct:.0f}% of expected and pressure is low: check the pump, "
              "main filter and supply.",
    },
    "low_pressure": {
        "fr": "Pression de ligne {pressure_bar:.2f} bar sous le minimum de {min_bar:.2f} bar : distribution inégale "
              "entre goutteurs.",
        "ar": "ضغط الخط {pressure_bar:.2f} بار أقل من الحد الأدنى {min_bar:.2f} بار: توزيع غير متساوٍ بين المنقطات.",
        "en": "Line pressure {pressure_bar:.2f} bar is below the {min_bar:.2f} bar minimum: uneven distribution "
              "between emitters.",
    },
    "high_pressure": {
        "fr": "Pression de ligne {pressure_bar:.2f} bar au-dessus du maximum de {max_bar:.2f} bar : risque "
              "d’éclatement des rampes ou des raccords.",
        "ar": "ضغط الخط {pressure_bar:.2f} بار أعلى من الحد الأقصى {max_bar:.2f} بار: خطر انفجار الأنابيب أو الوصلات.",
        "en": "Line pressure {pressure_bar:.2f} bar exceeds the {max_bar:.2f} bar maximum: risk of bursting "
              "laterals or fittings.",
    },
    "excess_consumption": {
        "fr": "{volume_l:.0f} L apportés aujourd’hui, soit {ratio_pct:.0f} % du besoin estimé de la culture "
              "({requirement_l:.0f} L).",
        "ar": "{volume_l:.0f} لتر أضيفت اليوم، أي {ratio_pct:.0f}% من احتياج المحصول المقدر ({requirement_l:.0f} لتر).",
        "en": "{volume_l:.0f} L applied today, {ratio_pct:.0f}% of the estimated crop requirement "
              "({requirement_l:.0f} L).",
    },
    "no_moisture_response": {
        "fr": "{volume_l:.0f} L apportés mais l’humidité racinaire n’a varié que de {rise_pct:+.1f} points (environ "
              "{expected_rise_pct:.1f} attendus) : l’eau n’atteint peut-être pas les racines (goutteurs bouchés "
              "ou déplacés, ou sonde défaillante).",
        "ar": "أضيفت {volume_l:.0f} لتر لكن رطوبة الجذور تغيرت فقط بـ {rise_pct:+.1f} نقطة (حوالي "
              "{expected_rise_pct:.1f} متوقعة): قد لا يصل الماء إلى الجذور (منقطات مسدودة أو منزاحة أو خلل في الحساس).",
        "en": "{volume_l:.0f} L were applied but root-zone moisture changed by only {rise_pct:+.1f} points "
              "(about {expected_rise_pct:.1f} expected): water may not be reaching the roots (blocked emitters, "
              "displaced drippers or sensor problem).",
    },
    "sensor_stuck": {
        "fr": "Le capteur {sensor} renvoie la même valeur ({value}) sur ses {points} dernières mesures.",
        "ar": "الحساس {sensor} يرسل نفس القيمة ({value}) في آخر {points} قياسات.",
        "en": "Sensor {sensor} has reported the same value ({value}) for its last {points} readings.",
    },
    "sensor_offline": {
        "fr": "Le capteur {sensor} n’a rien transmis depuis {since} UTC.",
        "ar": "لم يرسل الحساس {sensor} أي قياس منذ {since} (التوقيت العالمي).",
        "en": "Sensor {sensor} has not reported since {since} UTC.",
    },
    "air_temperature_high": {
        "fr": "Température de l’air {value:.1f} °C, au-dessus de la limite de {limit:.1f} °C fixée pour la serre "
              "(sur les {minutes:.0f} dernières minutes) : aérer ou ombrer.",
        "ar": "حرارة الهواء {value:.1f} °م، أعلى من الحد {limit:.1f} °م المحدد للبيت المحمي "
              "(خلال آخر {minutes:.0f} دقيقة): يجب التهوية أو التظليل.",
        "en": "Air temperature {value:.1f} °C is above the {limit:.1f} °C limit set for this greenhouse "
              "(over the last {minutes:.0f} minutes): ventilate or shade.",
    },
    "air_temperature_low": {
        "fr": "Température de l’air {value:.1f} °C, sous la limite de {limit:.1f} °C fixée pour la serre "
              "(sur les {minutes:.0f} dernières minutes) : risque de froid pour la culture.",
        "ar": "حرارة الهواء {value:.1f} °م، أقل من الحد {limit:.1f} °م المحدد للبيت المحمي "
              "(خلال آخر {minutes:.0f} دقيقة): خطر البرد على المحصول.",
        "en": "Air temperature {value:.1f} °C is below the {limit:.1f} °C limit set for this greenhouse "
              "(over the last {minutes:.0f} minutes): cold risk for the crop.",
    },
    "soil_moisture_low": {
        "fr": "Humidité racinaire {value:.1f} %, sous le seuil de stress de {limit:.1f} % calculé pour la zone : "
              "la culture manque d’eau.",
        "ar": "رطوبة الجذور {value:.1f}%، أقل من عتبة الإجهاد {limit:.1f}% المحسوبة للمنطقة: المحصول يحتاج إلى الماء.",
        "en": "Root-zone moisture {value:.1f}% is below the zone's calculated stress threshold of {limit:.1f}%: "
              "the crop is short of water.",
    },
    "soil_moisture_high": {
        "fr": "Humidité racinaire {value:.1f} %, au-dessus de la capacité au champ ({limit:.1f} %) depuis plusieurs "
              "mesures : excès d’eau, risque d’asphyxie racinaire et de lessivage des engrais.",
        "ar": "رطوبة الجذور {value:.1f}%، أعلى من السعة الحقلية ({limit:.1f}%) لعدة قياسات: "
              "فائض ماء وخطر اختناق الجذور وغسل الأسمدة.",
        "en": "Root-zone moisture {value:.1f}% has stayed above field capacity ({limit:.1f}%): too much water, "
              "risk of root asphyxia and fertiliser leaching.",
    },
    # errors
    "farm_paused": {
        "fr": "La ferme est en arrêt d’urgence depuis {since} : reprenez l’activité avant d’irriguer.",
        "ar": "الضيعة في توقف طارئ منذ {since}: استأنف النشاط قبل السقي.",
        "en": "The farm has been in emergency stop since {since}: resume it before irrigating.",
    },
    "plan_limit": {
        "fr": "L’abonnement « {plan} » permet {limit} zones ; {used} sont déjà configurées.",
        "ar": "الاشتراك «{plan}» يسمح بـ {limit} مناطق؛ {used} مهيأة بالفعل.",
        "en": "The '{plan}' plan allows {limit} zones; {used} are already configured.",
    },
    "cycle_open": {
        "fr": "La zone a déjà un cycle de culture en cours : clôturez-le d’abord.",
        "ar": "للمنطقة دورة زراعية جارية: أغلقها أولاً.",
        "en": "The zone already has an open crop cycle: close it first.",
    },
    # notifications
    "notify_alert": {
        "fr": "[OEPP] {severity} · {place} : {message}\n{url}",
        "ar": "[OEPP] {severity} · {place}: {message}\n{url}",
        "en": "[OEPP] {severity} · {place}: {message}\n{url}",
    },
    "notify_approval": {
        "fr": "[OEPP] {place} : irrigation proposée, {volume:.0f} L en {duration:.0f} min. Valider : {url}",
        "ar": "[OEPP] {place}: سقي مقترح، {volume:.0f} لتر خلال {duration:.0f} دقيقة. للموافقة: {url}",
        "en": "[OEPP] {place}: irrigation proposed, {volume:.0f} L over {duration:.0f} min. Approve: {url}",
    },
    "notify_irrigation_done": {
        "fr": "[OEPP] {place} : irrigation terminée, {volume:.0f} L en {duration:.0f} min.",
        "ar": "[OEPP] {place}: انتهى السقي، {volume:.0f} لتر خلال {duration:.0f} دقيقة.",
        "en": "[OEPP] {place}: irrigation finished, {volume:.0f} L in {duration:.0f} min.",
    },
    "notify_emergency_stop": {
        "fr": "[OEPP] {farm} : ARRÊT D’URGENCE déclenché par {by}. Toutes les vannes ont reçu l’ordre de fermeture.",
        "ar": "[OEPP] {farm}: تم تفعيل التوقف الطارئ من طرف {by}. أُرسل أمر الإغلاق إلى جميع الصمامات.",
        "en": "[OEPP] {farm}: EMERGENCY STOP by {by}. All valves were ordered to close.",
    },
    "notify_test": {
        "fr": "[OEPP] Message de test : vos alertes arriveront sur ce numéro.",
        "ar": "[OEPP] رسالة تجريبية: ستصلك التنبيهات على هذا الرقم.",
        "en": "[OEPP] Test message: your alerts will arrive on this number.",
    },
}


def _localize_params(code: str, params: dict, lang: str) -> dict:
    out = dict(params)
    if "stage" in out:
        out["stage"] = word(STAGES, out["stage"], lang)
    if "crop" in out:
        out["crop"] = word(CROPS, out["crop"], lang)
    if "severity" in out:
        out["severity"] = word(SEVERITIES, out["severity"], lang)
    return out


def translate(code: str, params: dict | None, lang: str) -> str | None:
    """Rendered template, or None when the code is unknown or a parameter is missing."""
    templates = T.get(code)
    if templates is None:
        return None
    template = templates.get(lang) or templates.get("en")
    try:
        return _Formatter(lang).format(template, **_localize_params(code, params or {}, lang))
    except (KeyError, ValueError, IndexError, TypeError):
        return None


def render(msg: dict, lang: str, fallback: str | None = None) -> str:
    """A stored {"code", "params", "text"} message in `lang`."""
    out = translate(msg.get("code", ""), msg.get("params"), lang)
    if out is not None:
        return out
    return fallback or msg.get("text") or msg.get("code", "")
