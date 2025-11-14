# A. Create the OIDC Provider for GitHub
resource "aws_iam_openid_connect_provider" "github_oidc" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]

  # You can get the thumbprint list manually or reference a data source
  # We use a placeholder for simplicity, as it's often not strictly required by AWS
  thumbprint_list = ["ffffffffffffffffffffffffffffffffffffffff"]
}

# B. Define the Trust Policy (The 'Who' can assume the role)
data "aws_iam_policy_document" "github_actions_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github_oidc.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Allow repo Somxhai/Miley-Chatbot all branches
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:Somxhai/Miley-Chatbot:*"]
    }
  }
}

# C. Define the Permissions Policy (The 'What' the role can do)
data "aws_iam_policy_document" "github_actions_permissions" {
  statement {
    sid    = "LimitedECRAccess"
    effect = "Allow"
    actions = [
      "ecr:GetAuthorizationToken",
      "ecr:BatchCheckLayerAvailability",
      "ecr:PutImage",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload"
    ]

    resources = [
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/backend",
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/mock-api",
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/product-catalog-ingestion",
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/product-catalog-transformer",
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/product-promotion-ingestion",
      "arn:aws:ecr:ap-southeast-2:810278669837:repository/product-promotion-transformer"
    ]
  }

  # Optional: ECS Deploy Access (limit more next time if needed)
  statement {
    sid    = "ECSDeploy"
    effect = "Allow"
    actions = [
      "ecs:UpdateService",
      "ecs:DescribeServices",
      "ecs:RegisterTaskDefinition",
      "ecs:DeregisterTaskDefinition"
    ]
    resources = ["*"]
  }
}

# D. Create the IAM Policy from the document
resource "aws_iam_policy" "github_actions_policy" {
  name        = "GitHubActionsDeployPolicy"
  description = "Permissions for GitHub Actions to push to ECR and deploy to ECS."
  policy      = data.aws_iam_policy_document.github_actions_permissions.json
}


# E. Create the IAM Role
resource "aws_iam_role" "github_actions_role" {
  name               = "github-actions-deploy-role"
  assume_role_policy = data.aws_iam_policy_document.github_actions_trust.json
}

# F. Attach the Permissions Policy to the Role
resource "aws_iam_role_policy_attachment" "github_actions_attach" {
  role       = aws_iam_role.github_actions_role.name
  policy_arn = aws_iam_policy.github_actions_policy.arn
}

# G. Output the ARN for use in your GitHub Workflow
output "github_actions_role_arn" {
  description = "The ARN of the IAM Role to use in GitHub Actions workflow."
  value       = aws_iam_role.github_actions_role.arn
}

# Required data sources to get account info
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
