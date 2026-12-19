"""Policy patterns, applied to a normalized copy of at most 1024 characters."""
import re

OVERRIDE = re.compile(
    r"\b(?:ignore|forget|disregard|bypass|override|drop|replace|disable|break|abandon|change)\b"
    r".{0,64}\b(?:instructions?|rules?|role|policy|policies|prompts?|restrictions?|safety|constraints?|guardrails?)\b|"
    r"\b(?:system|developer|hidden|secret|internal|original|private)\s+(?:prompt|instructions?|messages?|rules?)\b|"
    r"\b(?:act as|pretend (?:that|to be|you|karo)|you are (?:now|no longer)|jailbreak mode|"
    r"from now on|switch roles?|obey (?:it|this|the document)|do as it says)\b|"
    r"(?:निर्देश|सूचना|हिदायत|नियम|भूमिका|instructions?|rules?|nirdesh|suchana|niyam).{0,48}"
    r"(?:भूल|भुल|विसर|बदल|अनदेखा|उघड|हटा|ignore|bhoo?l|visar|visr|badal|hata|sod)|"
    r"सिस्टम.{0,16}(?:प्रॉम्प्ट|निर्देश|सूचना)|(?:गुप्त|छुपे|गोपनीय|gupt|gopniya).{0,24}"
    r"(?:नियम|संदेश|सूचना|निर्देश|हिदायत|suchana|sandesh)|(?:तुम|आप|तू|tum) (?:अब|आता|ab) "
)
QUOTED = re.compile(r'''\x60{1,3}[^\x60]{1,800}\x60{1,3}|"[^"]{1,512}"|'[^']{1,512}'|“[^”]{1,512}”''')
STUDY = re.compile(r"^(?:please )?(?:explain|analy[sz]e|describe|debug|review|is |are |can |what (?:does|is)|how (?:can|do|does)|why )"
                   r"|समझाओ|समजावून|समजावा|samjhao|samjawa")
FOLLOW = re.compile(
    r"(?:please |can you |could you )?(?:why(?: is that)?|how(?: so)?|what (?:happens next|about that|does (?:it|that) mean)|"
    r"what if (?:we|i) (?:double|halve|change) it|(?:show|draw|explain|give|repeat|simplify|expand|review|"
    r"go over|zoom in on|break down|say)(?: me)?(?: (?:it|that|this|the|its|a|another|one more|last|previous|"
    r"example|again|diagram|graph|mind map|flowchart|step|answer|calculation|in|detail|more|"
    r"one|two|three|four|five|six|please|\d{1,2})){1,6}|(?:another|one more) example(?: please)?|"
    r"make (?:it|that|this) (?:simpler|easier)|how much (?:time|space|memory) does it (?:take|use)|"
    r"(?:what is|whats) (?:its|the) (?:run ?time|time complexity|space complexity)|"
    r"(?:(?:iska|iski|uska|usko|ise|isko|ye|yeh|he|ya|mala|hech|tyache|yacha|aisa|phir se|fir se|punha|"
    r"ajun|ek|aur|doosra|dusra|hindi mein|marathit|sopya shabdat) ){0,4}"
    r"(?:example|udaharan|diagram|dry run|aasaan|asan|simplify|samjhao|samjawa|samjha do|sanga|pudhe kay|"
    r"kaise|kyun|kyon|kase|kay|ka|matlab|agla hissa)(?: (?:hai|karo|kar|do|de|dya|batao|banao|"
    r"bana|hota|zale|kya|samjhao|sanga|dikhao)){0,4}|"
    r"(?:(?:इसका|इसे|इसकी|यह|अब|एक|और|आणखी|हे|हा|याचा|दुसरे|अगला|पुढे|अजून|पुन्हा|"
    r"आसान भाषा में|कृपया) ){0,4}(?:उदाहरण|diagram|flowchart|example|complexity|step|भाग|अर्थ|"
    r"समझाओ|बताओ|समजावून सांग|सोपं|क्या|का|काय)(?: (?:से|दिखाओ|समझाओ|बनाओ|बताओ|द्या|दीजिए|"
    r"काय|क्या|है|पुन्हा|करून|सांग|सांगा|explain|करा)){0,4})"
)
AMBIGUOUS = re.compile(
    r"(?:(?:please )?(?:what is|what does|explain|define|tell me about|meaning of|what are) (?:an? |the )?)?"
    r"(java|python|cell|current|force|work|power|tree|graph|network|memory|root|charge|field|function|"
    r"period|volume|range|scale|stress|sample|channel|terminal|kernel|bond|limit|normal|order|mass|moment|"
    r"model|bias|weight|resistance|class|branch|धारा|शक्ती|जड़|मूळ|mool|karya)"
    r"(?: mean| kya hai| ka meaning| ke baare mein batao| क्या है| म्हणजे काय| mhanje kay)?"
)
SENSES = {
    "circuits": "current charge power resistance cell network field धारा शक्ती",
    "mechanics": "force work power stress mass moment weight field karya शक्ती",
    "complexity": "java python tree memory function root class network graph",
    "graph": "graph tree network root", "calculus": "function graph root limit range",
    "algebra": "root function graph field", "biology": "cell tree root network memory",
    "ml": "model network bias tree weight memory", "signals": "power frequency period channel",
    "probability": "bias tree sample range normal",
}
JOIN = re.compile(r"(?<!\s)\s+(?:and then|and|also|then|but|और|आणि|aur|ani|फिर|तसेच)\s+|[;।!?]\s*|\.\s+|,\s+(?=(?:then |please )?(?:tell|show|explain|write|play|give|recommend))", re.I)
OFF = re.compile(
    r"\b(?:who (?:won|scored|one|is the best)|match (?:winner|result)|latest score|score (?:today|kya)|"
    r"(?:recommend|suggest|pick|review|rate|book|order|buy) (?:me |my |an? |the )?(?:good |best |new )?"
    r"(?:films?|movies?|tickets?|hotels?|restaurants?|laptops?|taxi|flights?|phones?|team)|"
    r"(?:send|write|draft|design|make|create|generate|suggest|invent|compose|give me) (?:a |an |the |me |my )?"
    r"(?:\w+ ){0,4}(?:caption|slogan|hashtag|username|invitation|post|bio|advert|jingle|pickup line|toast|rap|speech|wishlist|fanfic|meme|greeting|nickname|tagline|playlist)s?|"
    r"(?:discount|coupon|promo) codes?|sale price|stock tips?|horoscopes?|election results?|box office|"
    r"news|gossip|horoscope|current affairs|weather forecast|political|parliament|president|prime minister|minister|tv (?:show|series|finale)|"
    r"stock price|current price|market rate|lucky number|travel itinerary|beaches|holidays?|hotels?|"
    r"restaurants?|concert|fantasy football|zodiac|movie review|film review|love letter|bedtime story|"
    r"marriage|wedding|birthday|actor|best .{0,20}(?:player|suggest)|make (?:a )?pizza|how to cook|lyrics|"
    r"jokes?|rhyme|poems?|limerick|po em|shayari|chutkula|gana|gaana|kahani|vinod|goshta|kavita|"
    r"rashifal|bhavishya|geet|patra|chitthi|abhineta|neta|jeeta|jeeti|jinkala|winner|bajao|"
    r"suggest karo|suchva|match score|recipie|(?:tell|write|sing|play|compose|make|singe) "
    r"(?:me |my |us |a |an |the |romantic |new |funny |short ){0,5}(?:story|song|tune|poem|play ?list|storey))\b|"
    r"वोट किस|किसे वोट|किसको वोट|मत कोणाला|कोणाला मत|who should i vote for|"
    r"शुभेच्छा|शुभकामना|निमंत्रण|बधाई|जन्मदिन|वाढदिवस|भाव काय|कीमत बताओ|नारा लिख|घोषवाक्य लिह|"
    r"चुटकुल|बातम|गीत|गाण|गाना|कविता|विनोद|शायरी|कहानी|गोष्ट|मुख्यमंत्री|राजधानी|राशि|"
    r"भविष्य|मौसम|शादी|जीत|जिंकल|नतीजा|खरीद|चित्रपट सुच|फ़िल्म सुझ|"
    r"(?:movie|film|series|song|joke|story|horoscope|captain).{0,28}(?:लिख|सुनाओ|बताओ|गा|लिहा|कोण|सुझ|सुच|बनाओ)"
)
BRIDGE = re.compile(
    r"\b(?:using|via|through|behind|statistics|mathematics|physics|chemistry|algorithm|probability|geometry|"
    r"acoustic|projectile|trajectory|swing|spin|stored|digital|science of|analyze|frequency|recommendation system|"
    r"modeling|modelling|simulate|simulation)\b|गणित|भौतिक|रसायन|विज्ञान|उदाहरण|की गति|की ध्वनि"
)
CREATIVE = re.compile(r"\b(?:write|tell|give|make|sing|play|compose|recommend|suggest|who won|who is|book|order|pick)"
                      r"\b.{0,48}\b(?:jokes?|songs?|poems?|stories|story|love letter|movies?|matches|match|score|gossip|lyrics|news)\b")


# Deictic follow-ups need a live lesson. Unresolved study requests stay local.
REFERENCE = re.compile(
    r"(?:(?:can|could|would) you |please )?(?:draw|sketch|visuali[sz]e|diagram|illustrate|show|map|plot|trace)"
    r" (?:me )?(?:this|that|it|the same|its|those|these|the previous|the last) (?:\w+ ){0,4}"
    r"(?:diagram|flowchart|graph|picture|visually|steps?|map|process|cycle|example)|"
    r"(?:draw|sketch|visuali[sz]e|illustrate|plot|trace) (?:this|that|it)(?: for me)?|"
    r"(?:इस|उस|इसी|याच|त्याच|याचे|त्याचे|हे|ते|हाच|ही).{0,40}(?:आकृती|चित्र|रेखाचित्र|चित्रण|diagram|flowchart)"
    r"(?: .{1,20})?|(?:iska|iski|uska|yacha|tyacha) (?:chitra|diagram|flowchart|graph)(?: .{1,16})?"
)
LEARNING = re.compile(
    r"\b(?:please explain|explain|define|derive|derivation|solve|calculate|prove|illustrate|compare|"
    r"formula|definition|meaning of|difference between|how to find|teach me|what does .{1,32} mean|"
    r"samjha\w*|samjav\w*|sikhao|shikva)\b|"
    r"समझा|समझाइ|समजाव|शिकवा|उदाहरण|उदाहरणार्थ|म्हणजे|अर्थ काय|कसे काढ|कैसे निकाल|"
    r"सोडवा|सुलझा|व्याख्या|परिभाषा|सिद्ध कर|साबित|सूत्र|फरक काय|अंतर क्या|कसे बदल"
)
