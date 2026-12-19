// Built-in imagery used whenever the admin has not uploaded their own (admin uploads always win).
const I = (n) => `/img/${n}`
export const LOGO = I('logo-mark.png')
export const LOGO_FULL = I('logo-full.png')

export const FALLBACK_HERO = [
  { id: 'fh1', url: I('hero-night.jpg'), alt_text: 'GRK Retreat lawn and stage at dusk', placement: 'hero' },
  { id: 'fh2', url: I('cabins-night.jpg'), alt_text: 'A-frame cabins at GRK Retreat', placement: 'hero' },
]
export const FALLBACK_ABOUT = [
  { id: 'fa1', url: I('venue-stage.jpg'), alt_text: 'The stage and lawn at GRK Retreat', placement: 'about' },
  { id: 'fa2', url: I('venue-cabins.jpg'), alt_text: 'A-frame cabins at GRK Retreat', placement: 'about' },
]
export const FALLBACK_GALLERY = [
  { id: 'fg1', url: I('venue-stage.jpg'), alt_text: 'Stage and lawn' },
  { id: 'fg2', url: I('art-dj.svg'), alt_text: 'DJ live illustration' },
  { id: 'fg3', url: I('venue-firepit.jpg'), alt_text: 'Fire camp area' },
  { id: 'fg4', url: I('art-fire.svg'), alt_text: 'Fire camp illustration' },
  { id: 'fg5', url: I('venue-cabins.jpg'), alt_text: 'A-frame cabins' },
  { id: 'fg6', url: I('art-crackers.svg'), alt_text: 'Cracker show illustration' },
  { id: 'fg7', url: I('art-food.svg'), alt_text: 'Unlimited food illustration' },
  { id: 'fg8', url: I('art-drinks.svg'), alt_text: 'Welcome drinks illustration' },
]

const ART = [
  [/cracker|firework|crack/i, 'art-crackers.svg'],
  [/dj|music|dance/i, 'art-dj.svg'],
  [/fire|camp|bonfire/i, 'art-fire.svg'],
  [/drink|welcome|mocktail|soft/i, 'art-drinks.svg'],
  [/food|dinner|buffet|feast|starter|snack/i, 'art-food.svg'],
]
const CYCLE = ['art-dj.svg', 'art-food.svg', 'art-fire.svg', 'art-crackers.svg', 'art-drinks.svg']
export const artFor = (title = '', i = 0) => I((ART.find(([re]) => re.test(title)) || [0, CYCLE[i % CYCLE.length]])[1])
