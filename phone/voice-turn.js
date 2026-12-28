// Prefer a quick first sentence for uncomplicated spoken questions. Preserve
// the chat's tools, response length, explicit controls and deeper turns.
export function voiceParams(params,mode,text,files){
 if(mode==='deep'||files?.length||text.length>180||text.split(/\s+/).length>27)return params
 if(Object.keys(params.model_controls||{}).length)return params
 for(const source of [params,params.custom_params||{}]){
  if(['chat_template_kwargs','reasoning_effort','thinking_token_budget','reasoning_budget'].some(k=>source[k]!=null))return params
 }
 const direct=/^(?:(?:please|hey|ok|okay|bonjour|alors|donc)[, ]+)?(?:(?:in (?:one|a) (?:short )?sentence|en une phrase)[, ]+)?(?:hi|hello|thanks?|thank you|good (?:morning|evening)|what|when|who|where|why|which|how (?:do|does|did|is|are)|tell me|give me a (?:brief|short)|define|translate|explain|and|et|quel(?:le)?s?|quand|comment|qui|où|pourquoi|dis[- ]moi|parle[- ]moi|explique|merci|bonjour|salut|traduis|c'est|qu'est)(?!\p{L})/iu
 // ASR may spell a requested length as a numeral. Distinguish that
 // formatting preference from numbers in the question itself.
 const content=text.replace(/\b(?:[1-9]|1\d)\s+(?=(?:(?:short|brief|courtes?)\s+)?(?:sentences?|words?|phrases?|mots?)\b)/giu,'one ')
 if(!direct.test(content.trim()))return params
 if(/\d|[=+×÷]|(?:^|[^\p{L}])(?:research|investigate|analy[sz]e|prove|compare|calculate|compute|in detail|reason|code|debug|implement|design|plan|evaluate|detailed|complex|sources?|latest|today|news|current|medical|legal|financial|dose|tax|should i|safe|risk|emergency|law|cherche|recherche|analys\w*|compar\w*|calcul\w*|preuve|détails?|actualités?|aujourd'hui|risque|urgence)(?!\p{L})/iu.test(content))return params
 return {...params,reasoning_effort:'low',thinking_token_budget:96}
}

// Only stream unambiguous public prose. Tool loops, code and unfinished
// markup may change before the final visible answer replaces the stream.
export function canNarrate(message,text){
 if(!text||message.error||message.role!=='assistant'||/[<◁\x60\[\]|]/u.test(text))return false
 if(!message.output?.length)return false
 return message.output.every(item=>!item||item.type==='reasoning'||(item.type==='message'&&(!item.role||item.role==='assistant')))
}
