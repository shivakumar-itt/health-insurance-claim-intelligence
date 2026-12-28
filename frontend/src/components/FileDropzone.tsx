import { useId, useRef, useState, type DragEvent } from 'react';

import { strings } from '../strings';
import { Icon } from './Icon';
import './components.css';

const PDF_MIME_TYPE = 'application/pdf';
const PDF_EXTENSION = '.pdf';

function isPdf(file: File): boolean {
  return file.type === PDF_MIME_TYPE || file.name.toLowerCase().endsWith(PDF_EXTENSION);
}

interface FileDropzoneProps {
  label: string;
  multiple?: boolean;
  disabled?: boolean;
  onFiles: (files: File[]) => void;
}

/**
 * Pick or drop PDF files. Non-PDF files are refused here as a hint only; the server checks
 * every file's content and size again.
 */
export function FileDropzone({
  label,
  multiple = false,
  disabled = false,
  onFiles,
}: FileDropzoneProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [rejected, setRejected] = useState<string[]>([]);

  function accept(fileList: FileList | null) {
    const files = Array.from(fileList ?? []);
    const chosen = multiple ? files : files.slice(0, 1);
    setRejected(chosen.filter((file) => !isPdf(file)).map((file) => file.name));
    const pdfs = chosen.filter(isPdf);
    if (pdfs.length > 0) onFiles(pdfs);
    if (inputRef.current) inputRef.current.value = '';
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!disabled) accept(event.dataTransfer.files);
  }

  return (
    <div
      className={`dropzone${dragging ? ' dropzone--active' : ''}`}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => {
        setDragging(false);
      }}
      onDrop={onDrop}
    >
      <span className="icon-tile">
        <Icon name="upload" />
      </span>
      <label htmlFor={inputId} className="dropzone__label">
        {label}
      </label>
      <input
        ref={inputRef}
        id={inputId}
        className="dropzone__input"
        type="file"
        accept={`${PDF_MIME_TYPE},${PDF_EXTENSION}`}
        multiple={multiple}
        disabled={disabled}
        onChange={(event) => {
          accept(event.target.files);
        }}
      />
      <span className="dropzone__hint">{strings.dropzone.dragHint}</span>
      {rejected.map((name) => (
        <p key={name} className="field-error" role="alert">
          {strings.dropzone.onlyPdf(name)}
        </p>
      ))}
    </div>
  );
}
