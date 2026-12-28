import { useState, type ComponentProps } from 'react';

const eyeProps = { viewBox: '0 0 20 20', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinejoin: 'round', strokeLinecap: 'round', 'aria-hidden': true } as const;

/** Password field with a button that shows or hides what was typed. */
export function PasswordInput({ showLabel, hideLabel, ...input }: Omit<ComponentProps<'input'>, 'type'> & { showLabel: string; hideLabel: string }) {
  const [shown, setShown] = useState(false);
  return (
    <div className="pw">
      <input {...input} type={shown ? 'text' : 'password'} />
      <button type="button" className="pw-toggle" aria-label={shown ? hideLabel : showLabel} onClick={() => setShown((s) => !s)}>
        {shown ? (
          <svg {...eyeProps}>
            <path d="M8.2 4.4A8.6 8.6 0 0 1 10 4.17C15.3 4.17 18.33 10 18.33 10a14.6 14.6 0 0 1-2.6 3.4M5.5 5.9A14.4 14.4 0 0 0 1.67 10S4.7 15.83 10 15.83c1.1 0 2.1-.25 3-.62" />
            <path d="M8.2 8.2a2.5 2.5 0 0 0 3.6 3.6M2.5 2.5l15 15" />
          </svg>
        ) : (
          <svg {...eyeProps}>
            <path d="M1.67 10S4.7 4.17 10 4.17 18.33 10 18.33 10 15.3 15.83 10 15.83 1.67 10 1.67 10Z" />
            <circle cx="10" cy="10" r="2.5" />
          </svg>
        )}
      </button>
    </div>
  );
}
