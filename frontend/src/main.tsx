import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from '@/app/App';
import { completeMicrosoftRedirect } from '@/features/auth/microsoft';
import '@/shared/styles/global.css';

// Coming back from Microsoft, take the sign-in answer out of the URL before the app (and its router) starts.
void completeMicrosoftRedirect().finally(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
