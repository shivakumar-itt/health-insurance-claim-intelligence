import { useId } from 'react';

import { strings } from '../../strings';
import type { TriState } from './formValues';

interface TriStateFieldProps {
  legend: string;
  value: TriState;
  onChange: (value: TriState) => void;
  disabled: boolean;
}

const OPTIONS: readonly { value: TriState; label: string }[] = [
  { value: 'yes', label: strings.common.yes },
  { value: 'no', label: strings.common.no },
  { value: 'unknown', label: strings.common.notSure },
];

/** A Yes / No / Not sure question. */
export function TriStateField({ legend, value, onChange, disabled }: TriStateFieldProps) {
  const name = useId();
  return (
    <fieldset className="field">
      <legend className="field__label">{legend}</legend>
      <div className="row">
        {OPTIONS.map((option) => (
          <label key={option.value} className="choice">
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              disabled={disabled}
              onChange={() => {
                onChange(option.value);
              }}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
