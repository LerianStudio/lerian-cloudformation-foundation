module.exports = {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'type-enum': [
      2,
      'always',
      [
        'feat',     // New feature (minor version bump)
        'fix',      // Bug fix (patch version bump)
        'docs',     // Documentation only
        'style',    // Code style (formatting, etc)
        'refactor', // Code refactoring (patch version bump)
        'perf',     // Performance improvement (patch version bump)
        'test',     // Adding tests
        'chore',    // Maintenance tasks
        'ci',       // CI/CD changes
        'build',    // Build system changes
        'revert',   // Revert previous commit
      ],
    ],
    'scope-enum': [
      1,
      'always',
      [
        // Core templates (templates/*.yaml)
        'agent',
        'alb-controller',
        'amazonmq',
        'documentdb',
        'eks',
        'elasticache',
        'external-dns',
        'foundation',
        'msk',
        'rds',
        'route53',
        'vpc',
        // Products (products/*)
        'fetcher',
        'flowker',
        'ledger',
        'matcher',
        'midaz',
        'plugin-access-manager',
        'plugin-br-bank-transfer-jd',
        'plugin-br-pix-direct-jd',
        'plugin-br-pix-indirect-btg',
        'plugin-br-pix-switch',
        'plugin-crm',
        'plugin-fees',
        'product-console',
        'reporter',
        'system-facts',
        'tracer',
        'underwriter',
        // Legacy product scope, still in use
        'midaz-infrastructure',
        // General
        'ci',
        'deps',
        'docs',
        'infra',
        'release',
        'scripts',
      ],
    ],
    'subject-case': [0],
    'body-max-line-length': [0],
  },
};
