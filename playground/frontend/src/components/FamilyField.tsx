/** Units that are products, where shoppers can switch from one to another. */
export const PRODUCT_UNITS = ["asin", "sku"];

export function FamilyField({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <label htmlFor="family-column" className="block text-sm font-semibold text-slate-700 mb-2">
        Product family column
      </label>
      <input
        id="family-column"
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="none"
        className="w-full rounded-xl border border-slate-200 px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-300"
      />
      <p className="text-xs text-slate-500 mt-1.5 leading-relaxed">
        The CSV column that groups products shoppers swap between, such as flavours of one
        drink. Whole families are compared, so a sale that moves to a sibling isn't counted as
        lost. Leave blank to compare single products, which can overstate the ad effect.
      </p>
    </div>
  );
}
