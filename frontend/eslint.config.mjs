import coreWebVitals from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const config = [
  { ignores: [".next/**", "next-env.d.ts", "src/lib/api-schema.ts"] },
  ...coreWebVitals,
  ...typescript,
  {
    rules: {
      "no-console": "error",
      "@typescript-eslint/no-unused-vars": "error",
    },
  },
];

export default config;
