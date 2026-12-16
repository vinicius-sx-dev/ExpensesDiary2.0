import tseslint from "typescript-eslint";
export default [
  { ignores: ["src/lib/generated/**", "dist*/**", "node_modules/**", ".expo/**"] },
  ...tseslint.configs.recommended,
  { files: ["src/components/AmbientLoop.tsx"], rules: { "@typescript-eslint/no-require-imports": ["error",{allow: ["^\\.\\./\\.\\./assets/ambient/[a-z]+\\.(mp4|jpg)$"]}] } },
];
