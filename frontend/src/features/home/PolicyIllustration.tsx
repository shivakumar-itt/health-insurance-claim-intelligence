import { Icon } from '../../components/Icon';

/** Decorative: a policy page with one clause marked, as the analysis does. */
export function PolicyIllustration() {
  return (
    <div className="policy-art" aria-hidden="true">
      <div className="policy-art__page policy-art__page--back" />
      <div className="policy-art__page">
        <span className="policy-art__line policy-art__line--title" />
        <span className="policy-art__line" />
        <span className="policy-art__line policy-art__line--short" />
        <span className="policy-art__line policy-art__line--marked" />
        <span className="policy-art__line policy-art__line--marked policy-art__line--short" />
        <span className="policy-art__line" />
        <span className="policy-art__line policy-art__line--short" />
        <span className="policy-art__stamp">
          <Icon name="check" />
        </span>
      </div>
    </div>
  );
}
