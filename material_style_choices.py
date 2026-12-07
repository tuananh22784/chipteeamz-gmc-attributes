"""Conservative per-row style candidates for Pending_Material.

Candidates are review hints, never approvals or new Material aliases.
Only known master styles or explicit aliases are selectable suggestions.
"""
import re
from material_rules import load_rules,normalized


def _tokens(s):
    return re.findall(r'[a-z0-9]+',normalized(s))


def _phrase(source,phrase):
    a=_tokens(source);b=_tokens(phrase)
    if not b or len(b)>len(a):return False
    return any(a[i:i+len(b)]==b for i in range(len(a)-len(b)+1))


def style_candidates(row,rules=None,limit=7,learned_styles=None):
    rules=rules if rules is not None else load_rules()
    preferred={}
    learned_styles=learned_styles or {}
    raw=normalized(row.get('variant_style'))
    learned=learned_styles.get(raw)
    if learned and normalized(learned) in rules:
        # Display a staff-learned candidate first, never auto-select it.
        preferred[rules[normalized(learned)]['style']]=200
    # Approved canonical spelling, NEVER unconstrained guess.
    for field,weight in (('variant_style',120),('resolved_style',100)):
        value=str(row.get(field) or '').strip()
        if value and normalized(value) in rules:
            target=rules[normalized(value)]['style']
            preferred[target]=max(preferred.get(target,0),weight)
    title=str(row.get('product_title') or '')
    # Title matches only recognizable subtype phrases; generic words are not evidence.
    for alias,rule in rules.items():
        toks=_tokens(alias)
        if len(toks)<2 or len(''.join(toks))<9:continue
        if _phrase(title,alias):
            target=rule['style']
            score=50+min(len(toks),12)*3
            preferred[target]=max(preferred.get(target,0),score)
    # If a title contains an unambiguous broad family, offer known subtypes as
    # *choices* without asserting any has been verified.
    if not preferred:
        clues=(('quarter zip',('quarter zip',)),('hoodie',('hoodie',)),
               ('sweatshirt',('sweatshirt',)),('polo',('polo',)),
               ('t shirt',('t shirt',)),('jersey',('jersey',)))
        for clue,needles in clues:
            if _phrase(title,clue):
                for rule in rules.values():
                    target=rule['style']
                    if any(_phrase(target,n) for n in needles):
                        preferred[target]=max(preferred.get(target,0),10)
                break
    if not preferred:
        # Ambiguous sales copy: present a SHORT master-backed review shortlist,
        # not a fabricated verified style. The employee must inspect Shopify.
        title_norm=normalized(title)
        if _phrase(title_norm,'sweater'):
            fallback=['Sweatshirt','220g air layer Sweatshirt','Quarter Zip Sweatshirt']
        elif _phrase(title_norm,'shirt') or _phrase(title_norm,'shirts'):
            is_women=any(_phrase(title_norm,t) for t in ('women','womens','ladies','female'))
            fallback=(['Women T-shirt','Women Short sleeve polo shirt',"Women's Long sleeve polo shirt",'Women Quarter Zip']
                      if is_women else ['T-shirt','Men Short sleeve polo shirt',"Men's Short Sleeve Quarter ZIp",'Long Sleeve UPF','Hawaiian Shirt'])
        else:
            fallback=[]
        for i,target in enumerate(fallback):
            if any(normalized(info['style'])==normalized(target) for info in rules.values()):
                preferred[target]=10-i
    ranked=sorted(preferred,key=lambda x:(-preferred[x],len(_tokens(x)),x.casefold()))
    return ranked[:limit]
