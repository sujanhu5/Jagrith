# CloudPay is a fictional company used only by the MoneyPath benchmark.
variable "payer_key" {}

variable "report_key" {}

variable "office_range" {
  default = "10.20.0.0/16"
}

resource "aws_security_group" "front" {
  ingress {
    from_port   = 443
    to_port     = 443
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "jobs" {
  ingress {
    from_port   = 443
    to_port     = 443
    cidr_blocks = [var.office_range]
  }
}

resource "aws_security_group" "report" {
  ingress {
    description = "public report"
    from_port   = 443
    to_port     = 443
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "payer" {
  ingress {
    from_port       = 443
    to_port         = 443
    security_groups = [aws_security_group.front.id, aws_security_group.jobs.id]
  }
}

resource "aws_lambda_function" "front" {
  function_name = "front"
  vpc_config {
    security_group_ids = [aws_security_group.front.id]
  }
  environment {
    variables = {
      PAYER_URL = "https://payer"
      PAYER_KEY = var.payer_key
      LIMIT     = "1000000"
    }
  }
}

resource "aws_lambda_function" "jobs" {
  function_name = "jobs"
  vpc_config {
    security_group_ids = [aws_security_group.jobs.id]
  }
  environment {
    variables = {
      PAYER_URL = "https://payer"
      PAYER_KEY = var.payer_key
    }
  }
}

resource "aws_lambda_function" "report" {
  function_name = "report"
  vpc_config {
    security_group_ids = [aws_security_group.report.id]
  }
  environment {
    variables = {
      SOURCE_URL = "https://front"
      REPORT_KEY = var.report_key
    }
  }
}

resource "aws_lambda_function" "payer" {
  function_name = "payer"
  memory_size   = 256
  vpc_config {
    security_group_ids = [aws_security_group.payer.id]
  }
  environment {
    variables = {
      PAYER_KEY = var.payer_key
    }
  }
}
