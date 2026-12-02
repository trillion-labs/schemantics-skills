// Only the newest request's answer is applied: a slow answer for something the user already
// clicked away from must not overwrite what they asked for since.
export function latestOnly() {
  let seq = 0;
  return async <T>(request: () => Promise<T>, apply: (value: T) => void): Promise<boolean> => {
    const mine = ++seq;
    const value = await request();
    if (mine !== seq) return false;
    apply(value);
    return true;
  };
}
