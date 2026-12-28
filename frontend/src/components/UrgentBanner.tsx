import { strings } from '../strings';
import './components.css';

/** Fixed banner on every screen (spec 8.10). */
export function UrgentBanner() {
  return (
    <div className="urgent-banner" role="note">
      {strings.banner.urgentTreatment}
    </div>
  );
}
