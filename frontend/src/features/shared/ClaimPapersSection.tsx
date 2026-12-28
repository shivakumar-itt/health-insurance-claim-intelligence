import { strings } from '../../strings';
import { EmptyState } from '../../components/EmptyState';
import { FileDropzone } from '../../components/FileDropzone';
import { FileRow } from '../../components/FileRow';
import type { ClaimPaper, DocumentType } from '../../types/api';

interface ClaimPapersSectionProps {
  papers: ClaimPaper[];
  onChange: (papers: ClaimPaper[]) => void;
  /** Types offered for each paper; the first is the default for a newly added file. */
  documentTypes: readonly DocumentType[];
  disabled: boolean;
  legend?: string;
  error?: string | undefined;
}

/** Claim papers (PDF), each with the document type the user says it is. */
export function ClaimPapersSection({
  papers,
  onChange,
  documentTypes,
  disabled,
  legend = strings.papers.legend,
  error,
}: ClaimPapersSectionProps) {
  const defaultType = documentTypes[0];

  function add(files: File[]) {
    if (defaultType === undefined) return;
    onChange([...papers, ...files.map((file) => ({ file, documentType: defaultType }))]);
  }

  function update(index: number, documentType: DocumentType) {
    onChange(papers.map((paper, i) => (i === index ? { ...paper, documentType } : paper)));
  }

  function remove(index: number) {
    onChange(papers.filter((_, i) => i !== index));
  }

  return (
    <fieldset className="fieldset">
      <legend>{legend}</legend>
      <p className="muted">{strings.papers.hint}</p>
      <FileDropzone
        label={strings.dropzone.chooseMany}
        multiple
        disabled={disabled}
        onFiles={add}
      />
      {papers.length === 0 ? (
        <EmptyState>{strings.papers.empty}</EmptyState>
      ) : (
        <ul className="stack plain-list" aria-label={legend}>
          {papers.map((paper, index) => (
            <li key={`${paper.file.name}-${String(index)}`}>
              <FileRow
                name={paper.file.name}
                disabled={disabled}
                onRemove={() => {
                  remove(index);
                }}
              >
                <select
                  aria-label={strings.papers.documentType(paper.file.name)}
                  value={paper.documentType}
                  disabled={disabled}
                  onChange={(event) => {
                    update(index, event.target.value as DocumentType);
                  }}
                >
                  {documentTypes.map((type) => (
                    <option key={type} value={type}>
                      {strings.labels.documentType[type]}
                    </option>
                  ))}
                </select>
              </FileRow>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
