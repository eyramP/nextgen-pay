const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** Whether part of an address is an id, before it goes into the address of the API */
export const isId = (value: unknown): value is string =>
  typeof value === "string" && ID.test(value);
