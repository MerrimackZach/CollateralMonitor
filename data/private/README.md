# data/private

Put real case files here, and nowhere else in the repo. Git ignores everything in this folder except this
README, the pre-commit hook in `.githooks/` refuses to commit anything from it, and a test fails if a file
from it is ever tracked (docs/security_plan.md).

Before a real file goes here:

- remove client names, docket numbers and anything else that identifies a person or a lawsuit;
- keep only what the app needs: case type, stage, dates, fee, fee share, state and MDL;
- have a written agreement with whoever owns the data.
