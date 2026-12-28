import { useState, type SubmitEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { api } from '../../api/client';
import { casePath, routePaths } from '../../app/routes';
import { Button } from '../../components/Button';
import { ErrorMessage } from '../../components/ErrorMessage';
import { LoadingState } from '../../components/LoadingState';
import { useSubmit } from '../../hooks/useAsync';
import { strings } from '../../strings';
import type { ClaimPaper, PolicyChoice, PreClaimDetails } from '../../types/api';
import { ClaimPapersSection } from '../shared/ClaimPapersSection';
import { CLAIM_PAPER_TYPES } from '../shared/documentTypes';
import {
  isValidAmount,
  isValidWholeNumber,
  optionalText,
  optionalWholeNumber,
  triStateValue,
  type TriState,
} from '../shared/formValues';
import { PolicySection } from '../shared/PolicySection';
import { TextField } from '../shared/TextField';
import { TriStateField } from '../shared/TriStateField';

interface FormState {
  treatment: string;
  plannedDate: string;
  estimatedCost: string;
  roomRentPerDay: string;
  stayDays: string;
  preExistingCondition: TriState;
  accident: boolean;
  nonDisclosureConcern: boolean;
}

type FormErrors = Partial<Record<keyof FormState | 'policy', string>>;

const EMPTY_FORM: FormState = {
  treatment: '',
  plannedDate: '',
  estimatedCost: '',
  roomRentPerDay: '',
  stayDays: '',
  preExistingCondition: 'unknown',
  accident: false,
  nonDisclosureConcern: false,
};

function validate(form: FormState, policy: PolicyChoice | null): FormErrors {
  const errors: FormErrors = {};
  if (policy === null) errors.policy = strings.policy.required;
  if (form.treatment.trim() === '') errors.treatment = strings.preClaim.treatmentRequired;
  if (!isValidAmount(form.estimatedCost)) errors.estimatedCost = strings.preClaim.amountInvalid;
  if (!isValidAmount(form.roomRentPerDay)) errors.roomRentPerDay = strings.preClaim.amountInvalid;
  if (!isValidWholeNumber(form.stayDays)) errors.stayDays = strings.preClaim.daysInvalid;
  return errors;
}

function toDetails(form: FormState): PreClaimDetails {
  const details: PreClaimDetails = {
    treatment: form.treatment.trim(),
    preExistingCondition: triStateValue(form.preExistingCondition),
    accident: form.accident,
    nonDisclosureConcern: form.nonDisclosureConcern,
  };
  const plannedDate = optionalText(form.plannedDate);
  const estimatedCost = optionalText(form.estimatedCost);
  const roomRentPerDay = optionalText(form.roomRentPerDay);
  const stayDays = optionalWholeNumber(form.stayDays);
  if (plannedDate !== undefined) details.plannedDate = plannedDate;
  if (estimatedCost !== undefined) details.estimatedCost = estimatedCost;
  if (roomRentPerDay !== undefined) details.roomRentPerDay = roomRentPerDay;
  if (stayDays !== undefined) details.stayDays = stayDays;
  return details;
}

/** Pre-claim: upload and details. On success, opens the saved case's result. */
export function PreClaimPage() {
  const navigate = useNavigate();
  const [policy, setPolicy] = useState<PolicyChoice | null>(null);
  const [papers, setPapers] = useState<ClaimPaper[]>([]);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [errors, setErrors] = useState<FormErrors>({});
  const { state, submit } = useSubmit(api.runPreClaim);
  const busy = state.status === 'submitting';

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = validate(form, policy);
    setErrors(found);
    if (policy === null || Object.keys(found).length > 0) return;
    const detail = await submit({ policy, documents: papers, details: toDetails(form) });
    if (detail) void navigate(casePath(detail.id));
  }

  return (
    <>
      <header className="page-header">
        <h1>{strings.preClaim.title}</h1>
        <p>{strings.preClaim.intro}</p>
        <Link to={routePaths.consistency}>{strings.preClaim.consistencyLink}</Link>
      </header>
      <form className="form" noValidate onSubmit={(event) => void onSubmit(event)}>
        <PolicySection value={policy} onChange={setPolicy} disabled={busy} error={errors.policy} />
        <fieldset className="fieldset">
          <legend>{strings.preClaim.detailsLegend}</legend>
          <TextField
            label={strings.preClaim.treatment}
            hint={strings.preClaim.treatmentHint}
            value={form.treatment}
            onChange={(value) => {
              set('treatment', value);
            }}
            disabled={busy}
            required
            error={errors.treatment}
          />
          <div className="field-grid">
            <TextField
              label={`${strings.preClaim.plannedDate} ${strings.common.optional}`}
              type="date"
              value={form.plannedDate}
              onChange={(value) => {
                set('plannedDate', value);
              }}
              disabled={busy}
            />
            <TextField
              label={`${strings.preClaim.estimatedCost} ${strings.common.optional}`}
              inputMode="decimal"
              value={form.estimatedCost}
              onChange={(value) => {
                set('estimatedCost', value);
              }}
              disabled={busy}
              error={errors.estimatedCost}
            />
            <TextField
              label={`${strings.preClaim.roomRentPerDay} ${strings.common.optional}`}
              inputMode="decimal"
              value={form.roomRentPerDay}
              onChange={(value) => {
                set('roomRentPerDay', value);
              }}
              disabled={busy}
              error={errors.roomRentPerDay}
            />
            <TextField
              label={`${strings.preClaim.stayDays} ${strings.common.optional}`}
              inputMode="numeric"
              value={form.stayDays}
              onChange={(value) => {
                set('stayDays', value);
              }}
              disabled={busy}
              error={errors.stayDays}
            />
          </div>
          <TriStateField
            legend={strings.preClaim.preExistingCondition}
            value={form.preExistingCondition}
            onChange={(value) => {
              set('preExistingCondition', value);
            }}
            disabled={busy}
          />
          <label className="choice">
            <input
              type="checkbox"
              checked={form.accident}
              disabled={busy}
              onChange={(event) => {
                set('accident', event.target.checked);
              }}
            />
            {strings.preClaim.accident}
          </label>
          <label className="choice">
            <input
              type="checkbox"
              checked={form.nonDisclosureConcern}
              disabled={busy}
              onChange={(event) => {
                set('nonDisclosureConcern', event.target.checked);
              }}
            />
            {strings.preClaim.nonDisclosureConcern}
          </label>
        </fieldset>
        <ClaimPapersSection
          papers={papers}
          onChange={setPapers}
          documentTypes={CLAIM_PAPER_TYPES}
          disabled={busy}
        />
        {state.status === 'error' && <ErrorMessage error={state.error} />}
        {busy ? (
          <LoadingState label={strings.common.analysing} />
        ) : (
          <div className="row">
            <Button type="submit">{strings.preClaim.submit}</Button>
          </div>
        )}
      </form>
    </>
  );
}
