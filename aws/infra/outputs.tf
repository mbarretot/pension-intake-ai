output "api_base" { value = aws_apigatewayv2_stage.default.invoke_url }
output "docs_bucket" { value = aws_s3_bucket.docs.id }
output "user_pool_id" { value = try(aws_cognito_user_pool.pool[0].id, null) }
output "user_pool_client_id" { value = try(aws_cognito_user_pool_client.portal[0].id, null) }
output "api_id" { value = aws_apigatewayv2_api.api.id }
