// MOCK DATA - frontend preview only (used in `npm run dev` when no backend is running).
export const mockEvent = {
  name: "GRK Retreat New Year's Eve (PLACEHOLDER NAME)",
  tagline: 'DJ live. Fire camp. Cracker show.',
  description: 'Ring in the new year at GRK Retreat with live DJ, unlimited food and a cracker show.',
  about_text: 'PLACEHOLDER - to be confirmed by the organiser.',
  start_at: '2026-12-31T19:00:00+05:30',
  end_at: null,
  venue_name: 'GRK Retreat',
  venue_address: 'PLACEHOLDER - address to be confirmed.',
  map_embed_url: '', parking_info: '', directions: '', contact_phone: '', contact_email: '',
  instagram_url: '', facebook_url: '', organizer_name: '', min_age: null,
  terms_text: 'PLACEHOLDER - terms to be supplied by the organiser.',
  tax_percent: '0', convenience_fee_percent: '0',
  images: [], experiences: [],
  programme: ['DJ live', 'Unlimited food', 'Fire camp', 'Cracker show', 'Unlimited welcome drinks and starter snacks']
    .map((t, i) => ({ id: i, title: t, description: '', start_time: null, end_time: null, image: null })),
  inclusions: ['DJ live', 'Unlimited food', 'Fire camp', 'Cracker show', 'Unlimited welcome drinks and starter snacks']
    .map((t, i) => ({ id: i, kind: 'standard', text: t })),
  rules: ['Entry requirements', 'Age & ID', 'Cancellation & refunds', 'Venue rules', 'Safety']
    .map((t, i) => ({ id: i, title: t, body: 'PLACEHOLDER - to be confirmed by the organiser.' })),
  faqs: ['How do I get my ticket?', 'Which payments are accepted?', 'Is there an age limit?']
    .map((q, i) => ({ id: i, question: q, answer: 'PLACEHOLDER - to be confirmed by the organiser.' })),
  ticket_types: [{
    id: 1, name: 'General Admission', description: '', price: '699.00', available: 100, on_sale: true,
    min_per_booking: 1, max_per_booking: 10,
    benefits: ['DJ live', 'Unlimited food', 'Fire camp', 'Cracker show', 'Unlimited welcome drinks and starter snacks'],
  }],
}
