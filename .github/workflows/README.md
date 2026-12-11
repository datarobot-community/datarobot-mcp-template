### **GitHub Workflows**

#### 📌 **Overview**

This directory (`.github/workflows/`) contains GitHub Actions workflow definitions that automate various tasks such as
CI/CD, releases, and repository synchronization.

#### ⚙️ **Workflows**

Below is a list of the workflows included in this repository:

| Workflow File                  | Purpose                                                           |
|--------------------------------|-------------------------------------------------------------------|
| `dockerfile-lint.yml`          | Run Hadolint to check Dockerfiles for best practices.             |
| `infra-python.yml`             | Lint, type-check and test the Pulumi code in `infra`.             |
| `shellcheck.yml`               | Run [shellcheck](https://github.com/koalaman/shellcheck/).        |
| `validate-windows-compatibility.yml` | Check that no file name breaks a Windows checkout.          |
| `yaml-format.yml`              | Run YAML linter tool (yamlfmt).                                   |

DataRobot's own copy of this repository runs more (the MCP server code's own tests, deployment
and tool end-to-end tests, license checks, CVE and merge automation). Those workflows need files,
DataRobot credentials or internal services the public template does not have, and are not part of it.

---

Feel free to update this document as new workflows are added or modified! ✨
