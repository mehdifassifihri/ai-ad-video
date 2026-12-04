import { loadFont } from '@remotion/google-fonts/InterTight';

// Same font as fixtures/fonts/InterTight-{Bold,ExtraBold}.ttf, which Python measures with.
export const { fontFamily } = loadFont('normal', { weights: ['700', '800'], subsets: ['latin'] });
