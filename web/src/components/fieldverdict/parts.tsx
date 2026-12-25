export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const fieldName = (f: string) => f.charAt(0).toUpperCase() + f.slice(1);
