import { useId, useState } from 'react';

import { api } from '../../api/client';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { FileDropzone } from '../../components/FileDropzone';
import { FileRow } from '../../components/FileRow';
import { LoadingState } from '../../components/LoadingState';
import { useAsync } from '../../hooks/useAsync';
import { strings } from '../../strings';
import { formatPageCount } from '../../strings/format';
import type { PolicyChoice } from '../../types/api';

type Mode = PolicyChoice['kind'];

interface PolicySectionProps {
  value: PolicyChoice | null;
  onChange: (value: PolicyChoice | null) => void;
  disabled: boolean;
  error?: string | undefined;
}

function StoredPolicyPicker({ value, onChange, disabled }: Omit<PolicySectionProps, 'error'>) {
  const selectId = useId();
  const policies = useAsync(api.listPolicies);

  if (policies.status === 'loading') return <LoadingState />;
  if (policies.status === 'error') {
    return (
      <div className="stack">
        <p className="field-error" role="alert">
          {strings.policy.storedLoadError}
        </p>
        <Button variant="secondary" onClick={policies.reload}>
          {strings.common.retry}
        </Button>
      </div>
    );
  }
  if (policies.data.length === 0) return <EmptyState>{strings.policy.storedEmpty}</EmptyState>;

  const selected = value?.kind === 'stored' ? value.policyId : '';
  return (
    <div className="field">
      <label htmlFor={selectId}>{strings.policy.storedSelect}</label>
      <select
        id={selectId}
        value={selected}
        disabled={disabled}
        onChange={(event) => {
          const policyId = event.target.value;
          onChange(policyId === '' ? null : { kind: 'stored', policyId });
        }}
      >
        <option value="">{strings.policy.storedSelect}</option>
        {policies.data.map((policy) => (
          <option key={policy.policyId} value={policy.policyId}>
            {strings.policy.storedOption(policy.fileName, formatPageCount(policy.pageCount))}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Upload the policy PDF, or reuse a policy that was indexed before (GET /policies). */
export function PolicySection({ value, onChange, disabled, error }: PolicySectionProps) {
  const [mode, setMode] = useState<Mode>(value?.kind ?? 'upload');
  const groupName = useId();

  function switchMode(next: Mode) {
    setMode(next);
    onChange(null);
  }

  return (
    <fieldset className="fieldset">
      <legend>{strings.policy.legend}</legend>
      <div className="row">
        <label className="choice">
          <input
            type="radio"
            name={groupName}
            checked={mode === 'upload'}
            disabled={disabled}
            onChange={() => {
              switchMode('upload');
            }}
          />
          {strings.policy.upload}
        </label>
        <label className="choice">
          <input
            type="radio"
            name={groupName}
            checked={mode === 'stored'}
            disabled={disabled}
            onChange={() => {
              switchMode('stored');
            }}
          />
          {strings.policy.stored}
        </label>
      </div>
      {mode === 'upload' ? (
        <>
          <FileDropzone
            label={strings.dropzone.choose}
            disabled={disabled}
            onFiles={([file]) => {
              if (file) onChange({ kind: 'upload', file });
            }}
          />
          {value?.kind === 'upload' && (
            <FileRow
              name={value.file.name}
              disabled={disabled}
              onRemove={() => {
                onChange(null);
              }}
            />
          )}
        </>
      ) : (
        <StoredPolicyPicker value={value} onChange={onChange} disabled={disabled} />
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
