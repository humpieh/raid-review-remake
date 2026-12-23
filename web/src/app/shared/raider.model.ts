/** A raider as the site's JSON describes one. */
export interface RaiderData {
  id: number;
  name: string;
  role: string | null;
  class_name: string | null;
  spec_name: string | null;
  is_active: boolean;
}
