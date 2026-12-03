// Hand-drawn line icons for the navigation, in the sketch's style (currentColor, so they follow the text).
export type IconName = 'services' | 'new' | 'history' | 'settings' | 'about' | 'signout';

const PATHS: Record<IconName, string> = {
  // a server rack
  services: 'M4 3.5 C7 3.2 12 3.3 14.2 3.6 L14 8.4 C11 8.7 7 8.6 4.1 8.3 Z M4.1 9.6 C7 9.4 11 9.5 14.1 9.8 L13.9 14.5 C11 14.8 7 14.7 4 14.4 Z M6.5 6 H8.5 M6.5 12.1 H8.5 M11.8 6 h0.1 M11.8 12.1 h0.1',
  // a plus in a wobbly circle
  new: 'M9 2.6 C13 2.4 15.6 5.2 15.4 9.1 C15.2 13 12.4 15.6 8.8 15.4 C5 15.2 2.5 12.6 2.6 8.8 C2.8 5.1 5.4 2.8 9 2.6 Z M9 5.8 L9.1 12.2 M5.9 9 L12.2 9.1',
  // a clock
  history: 'M9.2 2.5 C13.1 2.6 15.6 5.5 15.5 9.2 C15.3 12.9 12.6 15.6 8.9 15.5 C5.2 15.4 2.4 12.6 2.6 8.8 C2.7 5.3 5.5 2.4 9.2 2.5 Z M9 5.2 L9.1 9.3 L11.9 11',
  // a cog
  settings: 'M9 6.2 C10.6 6.1 11.9 7.4 11.8 9 C11.7 10.6 10.5 11.8 9 11.8 C7.4 11.7 6.2 10.5 6.2 9 C6.3 7.4 7.5 6.2 9 6.2 Z M9 2.2 V4.2 M9 13.8 V15.8 M2.2 9 H4.2 M13.8 9 H15.8 M4.2 4.2 L5.6 5.6 M12.4 12.4 L13.8 13.8 M13.8 4.2 L12.4 5.6 M5.6 12.4 L4.2 13.8',
  // a question mark in a speech bubble
  about: 'M3 4.2 C6.5 3.4 11.8 3.3 15.1 4.1 C15.6 7 15.5 9.4 15 11.6 C12.6 12.2 10 12.3 8 12.2 L4.8 15 L5.3 12 C4.4 11.9 3.6 11.8 3 11.6 C2.6 9 2.6 6.6 3 4.2 Z M7.4 6.6 C7.6 5.2 10.8 5 10.8 6.9 C10.8 8.2 9.1 8.2 9.1 9.4 M9.1 10.8 v0.1',
  // a door with an arrow
  signout: 'M7.5 3 C5.6 2.9 4.1 3 3.1 3.2 L3 14.8 C4.2 15 5.8 15.1 7.5 15 M7.5 9 L15.2 9.1 M12.3 6.1 L15.3 9.1 L12.4 12',
};

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" fill="none" aria-hidden>
      <path d={PATHS[name]} stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
