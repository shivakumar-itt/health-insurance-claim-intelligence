import { useState, type SubmitEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { api } from '../../api/client';
import { casePath } from '../../app/routes';
import { Button } from '../../components/Button';
import { ErrorMessage } from '../../components/ErrorMessage';
import { FileDropzone } from '../../components/FileDropzone';
import { FileRow } from '../../components/FileRow';
import { LoadingState } from '../../components/LoadingState';
import { useSubmit } from '../../hooks/useAsync';
import { strings } from '../../strings';
import {
  DocumentType,
  type ClaimPaper,
  type PolicyChoice,
  type PostClaimDetails,
} from '../../types/api';
import { ClaimPapersSection } from '../shared/ClaimPapersSection';
import { CLAIM_PAPER_TYPES } from '../shared/documentTypes';
import { isValidAmount, optionalText, triStateValue, type TriState } from '../shared/formValues';
import { PolicySection } from '../shared/PolicySection';
import { TextField } from '../shared/TextField';
import { TriStateField } from '../shared/TriStateField';

interface FormErrors {
  policy?: string;
  letter?: string;
  roomRentPerDay?: string;
}

function toDetails(treatment: string, preExisting: TriState, roomRent: string): PostClaimDetails {
  const details: PostClaimDetails = { preExistingCondition: triStateValue(preExisting) };
  const treatmentText = optionalText(treatment);
  const roomRentPerDay = optionalText(roomRent);
  if (treatmentText !== undefined) details.treatment = treatmentText;
  if (roomRentPerDay !== undefined) details.roomRentPerDay = roomRentPerDay;
  return details;
}

/** Post-claim: upload the policy, the rejection letter and the claim papers. */
export function PostClaimPage() {
  const navigate = useNavigate();
  const [policy, setPolicy] = useState<PolicyChoice | null>(null);
  const [letter, setLetter] = useState<File | null>(null);
  const [papers, setPapers] = useState<ClaimPaper[]>([]);
  const [treatment, setTreatment] = useState('');
  const [preExisting, setPreExisting] = useState<TriState>('unknown');
  const [roomRent, setRoomRent] = useState('');
  const [errors, setErrors] = useState<FormErrors>({});
  const { state, submit } = useSubmit(api.runPostClaim);
  const busy = state.status === 'submitting';

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const found: FormErrors = {};
    if (policy === null) found.policy = strings.policy.required;
    if (letter === null) found.letter = strings.postClaim.letterRequired;
    if (!isValidAmount(roomRent)) found.roomRentPerDay = strings.preClaim.amountInvalid;
    setErrors(found);
    if (policy === null || letter === null || Object.keys(found).length > 0) return;
    const documents = [{ file: letter, documentType: DocumentType.RejectionLetter }, ...papers];
    const detail = await submit({
      policy,
      documents,
      details: toDetails(treatment, preExisting, roomRent),
    });
    if (detail) void navigate(casePath(detail.id));
  }

  return (
    <>
      <header className="page-header">
        <h1>{strings.postClaim.title}</h1>
        <p>{strings.postClaim.intro}</p>
      </header>
      <form className="form" noValidate onSubmit={(event) => void onSubmit(event)}>
        <fieldset className="fieldset">
          <legend>{strings.postClaim.letterLegend}</legend>
          <FileDropzone
            label={strings.dropzone.choose}
            disabled={busy}
            onFiles={([file]) => {
              if (file) setLetter(file);
            }}
          />
          {letter !== null && (
            <FileRow
              name={letter.name}
              disabled={busy}
              onRemove={() => {
                setLetter(null);
              }}
            />
          )}
          {errors.letter && (
            <p className="field-error" role="alert">
              {errors.letter}
            </p>
          )}
        </fieldset>
        <PolicySection value={policy} onChange={setPolicy} disabled={busy} error={errors.policy} />
        <ClaimPapersSection
          papers={papers}
          onChange={setPapers}
          documentTypes={CLAIM_PAPER_TYPES}
          disabled={busy}
        />
        <fieldset className="fieldset">
          <legend>{strings.postClaim.detailsLegend}</legend>
          <div className="field-grid">
            <TextField
              label={`${strings.postClaim.treatment} ${strings.common.optional}`}
              value={treatment}
              onChange={setTreatment}
              disabled={busy}
            />
            <TextField
              label={`${strings.postClaim.roomRentPerDay} ${strings.common.optional}`}
              inputMode="decimal"
              value={roomRent}
              onChange={setRoomRent}
              disabled={busy}
              error={errors.roomRentPerDay}
            />
          </div>
          <TriStateField
            legend={strings.postClaim.preExistingCondition}
            value={preExisting}
            onChange={setPreExisting}
            disabled={busy}
          />
        </fieldset>
        {state.status === 'error' && <ErrorMessage error={state.error} />}
        {busy ? (
          <LoadingState label={strings.common.analysing} />
        ) : (
          <div className="row">
            <Button type="submit">{strings.postClaim.submit}</Button>
          </div>
        )}
      </form>
    </>
  );
}
