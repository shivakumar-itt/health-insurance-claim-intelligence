/** Address of an insurer's document, opened at a page if there is one. */
export function documentHref(url: string, page: number | null): string {
  return page === null ? url : `${url}#page=${String(page)}`;
}
