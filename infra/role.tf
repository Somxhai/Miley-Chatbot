# # A. Create IAM Role for GitHub Actions
# resource "aws_iam_role" "github_actions_role" {
#   name = "github-actions-deploy-role"
#
#   assume_role_policy = jsonencode({
#     Version : "2012-10-17",
#     Statement : [
#       {
#         Effect : "Allow",
#         Action : "sts:AssumeRole"
#       }
#     ]
#   })
# }
#
# # B. Policy Document (ECR + ECS Deploy)
# data "aws_iam_policy_document" "github_actions_permissions" {
#   statement {
#     sid    = "ECRPush"
#     effect = "Allow"
#     actions = [
#       "ecr:GetAuthorizationToken",
#       "ecr:BatchCheckLayerAvailability",
#       "ecr:PutImage",
#       "ecr:InitiateLayerUpload",
#       "ecr:UploadLayerPart",
#       "ecr:CompleteLayerUpload"
#     ]
#     resources = [
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/backend",
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/mock-api",
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/product-catalog-ingestion",
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/product-catalog-transformer",
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/product-promotion-ingestion",
#       "arn:aws:ecr:ap-southeast-2:${data.aws_caller_identity.current.account_id}:repository/product-promotion-transformer",
#     ]
#   }
#
#   statement {
#     sid    = "ECSDeploy"
#     effect = "Allow"
#     actions = [
#       "ecs:UpdateService",
#       "ecs:DescribeServices",
#       "ecs:RegisterTaskDefinition",
#       "ecs:DeregisterTaskDefinition"
#     ]
#     resources = ["*"]
#   }
# }
#
# # C. Create the IAM Policy
# resource "aws_iam_policy" "github_actions_policy" {
#   name        = "GitHubActionsDeployPolicy"
#   description = "Permissions for GitHub Actions to push to ECR and deploy to ECS."
#   policy      = data.aws_iam_policy_document.github_actions_permissions.json
# }
#
# # D. Attach Policy to Role
# resource "aws_iam_role_policy_attachment" "github_actions_attach" {
#   role       = aws_iam_role.github_actions_role.name
#   policy_arn = aws_iam_policy.github_actions_policy.arn
# }
#
# # Useful data sources
# data "aws_caller_identity" "current" {}
# data "aws_region" "current" {}
#
# # Output
# output "github_actions_role_arn" {
#   description = "IAM Role ARN for GitHub Actions"
#   value       = aws_iam_role.github_actions_role.arn
# }
