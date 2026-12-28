import { useCallback, useEffect, useRef, useState } from 'react';

export type AsyncState<T> =
  { status: 'loading' } | { status: 'success'; data: T } | { status: 'error'; error: unknown };

/**
 * Runs `load` on mount and whenever `reload` is called. Results from a superseded or
 * unmounted call are ignored, so a slow first response never overwrites a newer one.
 */
export function useAsync<T>(load: () => Promise<T>): AsyncState<T> & { reload: () => void } {
  const [state, setState] = useState<AsyncState<T>>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const loadRef = useRef(load);

  useEffect(() => {
    loadRef.current = load;
  }, [load]);

  useEffect(() => {
    let active = true;
    loadRef
      .current()
      .then((data) => {
        if (active) setState({ status: 'success', data });
      })
      .catch((error: unknown) => {
        if (active) setState({ status: 'error', error });
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  const reload = useCallback(() => {
    setState({ status: 'loading' });
    setAttempt((value) => value + 1);
  }, []);

  return { ...state, reload };
}

export type SubmitState<T> =
  | { status: 'idle' }
  | { status: 'submitting' }
  | { status: 'success'; data: T }
  | { status: 'error'; error: unknown };

/** Tracks one user-triggered request, such as a form submit. */
export function useSubmit<TArgs extends unknown[], T>(
  action: (...args: TArgs) => Promise<T>,
): { state: SubmitState<T>; submit: (...args: TArgs) => Promise<T | undefined> } {
  const [state, setState] = useState<SubmitState<T>>({ status: 'idle' });
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const submit = useCallback(
    async (...args: TArgs) => {
      setState({ status: 'submitting' });
      try {
        const data = await action(...args);
        if (mounted.current) setState({ status: 'success', data });
        return data;
      } catch (error) {
        if (mounted.current) setState({ status: 'error', error });
        return undefined;
      }
    },
    [action],
  );

  return { state, submit };
}
