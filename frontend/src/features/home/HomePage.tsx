import { routePaths } from '../../app/routes';
import { ButtonLink } from '../../components/Button';
import { Disclaimer } from '../../components/Disclaimer';
import { Icon, type IconName } from '../../components/Icon';
import { strings } from '../../strings';
import { SavedCasesTable } from '../cases/SavedCasesTable';
import { PlansSection } from '../plans/PlansSection';
import { PolicyIllustration } from './PolicyIllustration';
import './home.css';

interface FlowCardProps {
  id: string;
  icon: IconName;
  title: string;
  text: string;
  action: string;
  to: string;
}

function FlowCard({ id, icon, title, text, action, to }: FlowCardProps) {
  return (
    <section className="card flow-card" aria-labelledby={id}>
      <span className="icon-tile">
        <Icon name={icon} />
      </span>
      <h2 id={id}>{title}</h2>
      <p>{text}</p>
      <ButtonLink to={to} className="flow-card__action">
        {action}
        <Icon name="arrow" />
      </ButtonLink>
    </section>
  );
}

/** Home: disclaimer, the Pre-claim and Post-claim cards, insurance plans and the Saved cases table. */
export function HomePage() {
  return (
    <>
      <section className="hero">
        <div className="hero__text">
          <h1>{strings.app.name}</h1>
          <p>{strings.app.tagline}</p>
        </div>
        <PolicyIllustration />
      </section>
      <div className="card-grid home-flows">
        <FlowCard
          id="home-preclaim"
          icon="calendar"
          title={strings.home.preClaimTitle}
          text={strings.home.preClaimText}
          action={strings.home.preClaimAction}
          to={routePaths.preClaim}
        />
        <FlowCard
          id="home-postclaim"
          icon="letter"
          title={strings.home.postClaimTitle}
          text={strings.home.postClaimText}
          action={strings.home.postClaimAction}
          to={routePaths.postClaim}
        />
      </div>
      <Disclaimer />
      <PlansSection />
      <section className="card" aria-labelledby="home-cases">
        <h2 id="home-cases">{strings.cases.title}</h2>
        <SavedCasesTable />
      </section>
    </>
  );
}
