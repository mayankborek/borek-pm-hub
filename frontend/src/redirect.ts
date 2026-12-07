// Silent token renewal: MSAL's hidden iframe lands here after login.microsoftonline.com and this hands the
// response back to the app window. Kept separate from main.tsx so no app code runs inside the frame.
import { broadcastResponseToMainFrame } from '@azure/msal-browser/redirect-bridge';

broadcastResponseToMainFrame().catch(() => {});
