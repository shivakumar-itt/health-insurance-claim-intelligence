import type { ReactNode } from 'react';

import { strings } from '../strings';
import { Button } from './Button';
import { Icon } from './Icon';
import './components.css';

interface FileRowProps {
  name: string;
  disabled: boolean;
  onRemove: () => void;
  /** Controls between the name and the remove button, e.g. the document type. */
  children?: ReactNode;
}

/** A chosen file, with its remove button. */
export function FileRow({ name, disabled, onRemove, children }: FileRowProps) {
  return (
    <div className="file-row">
      <span className="icon-tile icon-tile--small">
        <Icon name="file" />
      </span>
      <span className="file-row__name">{name}</span>
      {children}
      <Button variant="secondary" disabled={disabled} onClick={onRemove}>
        {strings.common.remove}
      </Button>
    </div>
  );
}
