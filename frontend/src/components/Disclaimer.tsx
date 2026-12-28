import { strings } from '../strings';
import './Disclaimer.css';

/** Shown on the home screen and on every result screen. */
export function Disclaimer() {
  return (
    <aside className="disclaimer" aria-label={strings.disclaimer.title}>
      <strong className="disclaimer__title">{strings.disclaimer.title}</strong>
      <p className="disclaimer__text">{strings.disclaimer.guidanceOnly}</p>
    </aside>
  );
}
