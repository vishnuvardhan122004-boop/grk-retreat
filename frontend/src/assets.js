// Built-in imagery used whenever the admin has not uploaded their own (admin uploads always win).
const I = (n) => `/img/${n}`
export const LOGO = I('logo-mark.png')
export const LOGO_FULL = I('logo-full.png')

export const FALLBACK_HERO = [
  { id: 'fh0', url: I('photo-dj.jpg'), alt_text: 'DJ stage and guests at GRK Retreat', placement: 'hero' },
  { id: 'fh1', url: I('photo-fire.jpg'), alt_text: 'Fire camp at GRK Retreat', placement: 'hero' },
  { id: 'fh2', url: I('venue-stage.jpg'), alt_text: 'The stage and lawn at GRK Retreat', placement: 'hero' },
]
export const FALLBACK_ABOUT = [
  { id: 'fa0', url: I('photo-dj.jpg'), alt_text: 'DJ stage and guests at GRK Retreat', placement: 'about' },
]
export const FALLBACK_GALLERY = [
  { id: 'fg1', url: I('venue-stage.jpg'), alt_text: 'Stage and lawn' },
  { id: 'fg2', url: I('photo-dj.jpg'), alt_text: 'DJ live at GRK Retreat' },
  { id: 'fg3', url: I('photo-fire.jpg'), alt_text: 'Fire camp' },
  { id: 'fg5', url: I('venue-cabins.jpg'), alt_text: 'A-frame cabins' },
  { id: 'fg6', url: I('photo-crackers.jpg'), alt_text: 'Cracker show' },
  { id: 'fg7', url: I('photo-food.jpg'), alt_text: 'Unlimited food' },
  { id: 'fg8', url: I('photo-drinks.jpg'), alt_text: 'Welcome drinks' },
]

const ART = [
  [/cracker|firework|crack/i, 'photo-crackers.jpg'],
  [/dj|music|dance/i, 'photo-dj.jpg'],
  [/fire|camp|bonfire/i, 'photo-fire.jpg'],
  [/drink|welcome|mocktail|soft/i, 'photo-drinks.jpg'],
  [/food|dinner|buffet|feast|starter|snack/i, 'photo-food.jpg'],
]
const CYCLE = ['photo-dj.jpg', 'photo-food.jpg', 'photo-fire.jpg', 'photo-crackers.jpg', 'photo-drinks.jpg']
// Keep the subject centred when a photo is cropped to the card shape.
export const posFor = (src = '') => (/photo-dj/.test(src) ? '50% 62%' : /photo-food/.test(src) ? '50% 42%' : /photo-fire/.test(src) ? '50% 70%' : '50% 50%')
export const artFor = (title = '', i = 0) => I((ART.find(([re]) => re.test(title)) || [0, CYCLE[i % CYCLE.length]])[1])
