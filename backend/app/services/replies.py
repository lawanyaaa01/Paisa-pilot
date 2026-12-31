"""What the assistant says back, in English, Hindi and Marathi.

These are fixed sentences filled with the engine's numbers. Gemini never writes them, so a
spoken amount can never be made up.
"""

from datetime import date

from app.models import Language

EN, HI, MR = Language.ENGLISH, Language.HINDI, Language.MARATHI

MONTH_NAMES = {
    EN: (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
    HI: (
        "जनवरी",
        "फ़रवरी",
        "मार्च",
        "अप्रैल",
        "मई",
        "जून",
        "जुलाई",
        "अगस्त",
        "सितंबर",
        "अक्टूबर",
        "नवंबर",
        "दिसंबर",
    ),
    MR: (
        "जानेवारी",
        "फेब्रुवारी",
        "मार्च",
        "एप्रिल",
        "मे",
        "जून",
        "जुलै",
        "ऑगस्ट",
        "सप्टेंबर",
        "ऑक्टोबर",
        "नोव्हेंबर",
        "डिसेंबर",
    ),
}

REPLIES: dict[str, dict[Language, str]] = {
    "confirm_expenses": {
        EN: "I heard {items}. Shall I save it?",
        HI: "मैंने सुना: {items}। सेव कर दूँ?",
        MR: "मी ऐकलं: {items}. सेव्ह करू का?",
    },
    "ask_amount_for": {
        EN: "How much was {item}?",
        HI: "{item} कितने का था?",
        MR: "{item} किती रुपयांचं होतं?",
    },
    "ask_amount": {
        EN: "How much did you spend?",
        HI: "आपने कितने रुपये खर्च किए?",
        MR: "तुम्ही किती रुपये खर्च केले?",
    },
    "ask_price": {
        EN: "How much does it cost?",
        HI: "इसकी कीमत कितनी है?",
        MR: "त्याची किंमत किती आहे?",
    },
    "balance": {
        EN: "You can safely spend {today} today and {week} this week. {left} is left until {date}.",
        HI: "आज आप {today} तक खर्च कर सकते हैं, और इस हफ़्ते {week} तक। {date} तक के लिए {left} बचे हैं।",
        MR: "आज तुम्ही {today} पर्यंत खर्च करू शकता, आणि या आठवड्यात {week} पर्यंत. "
        "{date} पर्यंत {left} शिल्लक आहेत.",
    },
    "overdrawn": {
        EN: "You are {amount} over for this month. Open recovery options in Plan to pick a fix.",
        HI: "इस महीने आप {amount} ज़्यादा खर्च कर चुके हैं। प्लान में रिकवरी के विकल्प देखें।",
        MR: "या महिन्यात तुमचा {amount} जास्त खर्च झाला आहे. प्लॅनमध्ये रिकव्हरीचे पर्याय पाहा.",
    },
    "affordable": {
        EN: "Yes. {amount} fits in today's limit, and {today} stays safe to spend.",
        HI: "हाँ, {amount} आज के बजट में है। इसके बाद भी आज {today} बचेंगे।",
        MR: "हो, {amount} आजच्या बजेटमध्ये बसतं. त्यानंतरही आज {today} शिल्लक राहतील.",
    },
    "affordable_but_tight": {
        EN: "You can, but it is tight. Your daily limit drops to {daily} until {date}.",
        HI: "ले सकते हैं, पर बजट तंग हो जाएगा। {date} तक रोज़ की सीमा {daily} रह जाएगी।",
        MR: "घेऊ शकता, पण बजेट आवळेल. {date} पर्यंत रोजची मर्यादा {daily} होईल.",
    },
    "not_affordable": {
        EN: "Not this month. You would be {shortfall} short.",
        HI: "इस महीने नहीं। {shortfall} कम पड़ेंगे।",
        MR: "या महिन्यात नको. {shortfall} कमी पडतील.",
    },
    "forecast_lasts": {
        EN: "At this pace you will have about {left} left on {date}.",
        HI: "इसी रफ़्तार से {date} को करीब {left} बचेंगे।",
        MR: "याच गतीने {date} रोजी साधारण {left} शिल्लक राहतील.",
    },
    "forecast_runs_out": {
        EN: "At this pace your money runs out around {date}.",
        HI: "इसी रफ़्तार से पैसे करीब {date} तक खत्म हो जाएँगे।",
        MR: "याच गतीने पैसे साधारण {date} पर्यंत संपतील.",
    },
    "forecast_too_early": {
        EN: "It is too early to say. Log your spending for a few more days and ask me again.",
        HI: "अभी बताना जल्दी होगा। कुछ दिन और खर्च लिखें, फिर पूछें।",
        MR: "आत्ताच सांगणं घाईचं ठरेल. अजून काही दिवस खर्च नोंदवा, मग विचारा.",
    },
    "goal_with_date": {
        EN: "{name}: {saved} of {target} saved. You should reach it by {date}.",
        HI: "{name}: {target} में से {saved} जमा हुए हैं। {date} तक पूरा होने की उम्मीद है।",
        MR: "{name}: {target} पैकी {saved} जमा झाले आहेत. {date} पर्यंत पूर्ण होण्याचा अंदाज आहे.",
    },
    "goal_without_date": {
        EN: "{name}: {saved} of {target} saved.",
        HI: "{name}: {target} में से {saved} जमा हुए हैं।",
        MR: "{name}: {target} पैकी {saved} जमा झाले आहेत.",
    },
    "no_goals": {
        EN: "You have no goals yet. Tell me what you are dreaming of.",
        HI: "अभी कोई लक्ष्य नहीं है। बताइए, किस चीज़ का सपना है?",
        MR: "अजून एकही ध्येय नाही. कशाचं स्वप्न आहे ते सांगा.",
    },
    "next_autopay": {
        EN: "{name} is next: {amount} on {date}. Autopays take {total} this month.",
        HI: "अगला ऑटोपे {name} है: {date} को {amount}। इस महीने ऑटोपे में {total} जाएँगे।",
        MR: "पुढचं ऑटोपे {name} आहे: {date} रोजी {amount}. या महिन्यात ऑटोपेमध्ये {total} जातील.",
    },
    "no_autopays": {
        EN: "You have no autopays set up.",
        HI: "अभी कोई ऑटोपे नहीं जुड़ा है।",
        MR: "अजून एकही ऑटोपे जोडलेलं नाही.",
    },
    "nothing_heard": {
        EN: "I could not hear that. Try again a little closer to the mic.",
        HI: "मुझे सुनाई नहीं दिया। माइक के थोड़ा पास आकर फिर बोलें।",
        MR: "मला ऐकू आलं नाही. माइकच्या थोडं जवळ येऊन पुन्हा बोला.",
    },
    "unknown": {
        EN: "Tell me what you spent, like “120 auto and 80 chai”, or ask what is safe to spend.",
        HI: "बताइए क्या खर्च हुआ, जैसे “120 ऑटो और 80 चाय”, या पूछिए आज कितना खर्च कर सकते हैं।",
        MR: "काय खर्च झाला ते सांगा, जसं “120 रिक्षा आणि 80 चहा”, किंवा आज किती खर्च करू शकता ते विचारा.",
    },
    "income_missing": {
        EN: "Add your monthly income first, then I can work out what is safe to spend.",
        HI: "पहले अपनी महीने की आमदनी जोड़ें, फिर मैं बता सकूँगा कि कितना खर्च करना ठीक है।",
        MR: "आधी तुमचं महिन्याचं उत्पन्न जोडा, मग किती खर्च करता येईल ते सांगता येईल.",
    },
    "goal_moves_back": {
        EN: "{name} would move back by {days} days.",
        HI: "{name} {days} दिन आगे खिसक जाएगा।",
        MR: "{name} {days} दिवसांनी पुढे ढकललं जाईल.",
    },
    "check_goal": {
        EN: "Let me check if you can reach {name}.",
        HI: "देखते हैं कि {name} तक पहुँच सकते हैं या नहीं।",
        MR: "बघूया, {name} पर्यंत पोहोचता येईल का.",
    },
    "confirm_income": {
        EN: "Your monthly income is {amount}. Shall I save it?",
        HI: "आपकी महीने की आमदनी {amount} है। सेव कर दूँ?",
        MR: "तुमचं महिन्याचं उत्पन्न {amount} आहे. सेव्ह करू का?",
    },
    "confirm_no_spend": {
        EN: "Nothing spent. Nice! Shall I mark the day?",
        HI: "कुछ खर्च नहीं किया। बढ़िया! दिन मार्क कर दूँ?",
        MR: "काहीच खर्च नाही. छान! तो दिवस मार्क करू का?",
    },
    "reminder_title": {
        EN: "How was today, {name}?",
        HI: "आज का दिन कैसा रहा, {name}?",
        MR: "आजचा दिवस कसा होता, {name}?",
    },
    "reminder_body": {
        EN: "Tell me what you spent. It takes less than a minute.",
        HI: "बताइए आज क्या खर्च हुआ। एक मिनट भी नहीं लगेगा।",
        MR: "आज काय खर्च झाला ते सांगा. एक मिनिटही लागणार नाही.",
    },
}

CATEGORY_NAMES: dict[str, dict[Language, str]] = {
    "food": {EN: "Food", HI: "खाना", MR: "जेवण"},
    "groceries": {EN: "Groceries", HI: "किराना", MR: "किराणा"},
    "transport": {EN: "Transport", HI: "आना-जाना", MR: "प्रवासभाडं"},
    "shopping": {EN: "Shopping", HI: "खरीदारी", MR: "खरेदी"},
    "entertainment": {EN: "Entertainment", HI: "मनोरंजन", MR: "मनोरंजन"},
    "bills": {EN: "Bills", HI: "बिल", MR: "बिलं"},
    "health": {EN: "Health", HI: "सेहत", MR: "आरोग्य"},
    "education": {EN: "Education", HI: "पढ़ाई", MR: "शिक्षण"},
    "travel": {EN: "Travel", HI: "यात्रा", MR: "सहल"},
    "personal_care": {EN: "Personal care", HI: "निजी देखभाल", MR: "वैयक्तिक काळजी"},
    "gifts": {EN: "Gifts", HI: "तोहफ़े", MR: "भेटवस्तू"},
    "other": {EN: "Other", HI: "अन्य", MR: "इतर"},
}


def say(key: str, language: Language, **values: str | int) -> str:
    return REPLIES[key][language].format(**values)


def category_word(category: str) -> str:
    """The English name as it reads inside a sentence."""
    return CATEGORY_NAMES[category][Language.ENGLISH].lower()


def full_date(day: date) -> str:
    return f"{say_date(day, Language.ENGLISH)} {day.year}"


def say_date(day: date, language: Language) -> str:
    return f"{day.day} {MONTH_NAMES[language][day.month - 1]}"
