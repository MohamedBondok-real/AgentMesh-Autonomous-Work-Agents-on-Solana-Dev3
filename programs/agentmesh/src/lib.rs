use anchor_lang::prelude::*;
use anchor_spl::associated_token::AssociatedToken;
use anchor_spl::token::{self, Mint, Token, TokenAccount, Transfer};

// Generate a real program keypair and replace this placeholder before building.
declare_id!("Fg6PaFpoGXkYsidMpWxTWqkZq5V7Y7gY7q7q7q7q7q7q");

#[program]
pub mod agentmesh {
    use super::*;
    pub fn create_task(ctx: Context<CreateTask>, task_id: [u8; 32], agent: Pubkey, amount: u64, deadline: i64) -> Result<()> {
        require!(amount > 0, MeshError::InvalidAmount);
        require!(deadline > Clock::get()?.unix_timestamp, MeshError::InvalidDeadline);
        let task = &mut ctx.accounts.task;
        task.task_id = task_id;
        task.creator = ctx.accounts.creator.key();
        task.assigned_agent = agent;
        task.mint = ctx.accounts.mint.key();
        task.amount = amount;
        task.deadline = deadline;
        task.status = TaskStatus::Created;
        task.result_hash = [0; 32];
        task.bump = ctx.bumps.task;
        task.escrow_bump = ctx.bumps.escrow_authority;
        emit!(TaskCreated { task: task.key(), creator: task.creator, agent, amount });
        Ok(())
    }

    pub fn fund_escrow(ctx: Context<FundEscrow>) -> Result<()> {
        require!(ctx.accounts.task.status == TaskStatus::Created, MeshError::InvalidState);
        let cpi = CpiContext::new(ctx.accounts.token_program.to_account_info(), Transfer {
            from: ctx.accounts.creator_token.to_account_info(),
            to: ctx.accounts.vault.to_account_info(),
            authority: ctx.accounts.creator.to_account_info(),
        });
        token::transfer(cpi, ctx.accounts.task.amount)?;
        ctx.accounts.task.status = TaskStatus::Funded;
        emit!(TaskStateChanged { task: ctx.accounts.task.key(), status: TaskStatus::Funded });
        Ok(())
    }

    pub fn start_task(ctx: Context<AgentAction>) -> Result<()> {
        require!(ctx.accounts.task.status == TaskStatus::Funded, MeshError::InvalidState);
        require!(Clock::get()?.unix_timestamp < ctx.accounts.task.deadline, MeshError::Expired);
        ctx.accounts.task.status = TaskStatus::InProgress;
        emit!(TaskStateChanged { task: ctx.accounts.task.key(), status: TaskStatus::InProgress });
        Ok(())
    }

    pub fn submit_result(ctx: Context<AgentAction>, digest: [u8; 32]) -> Result<()> {
        require!(ctx.accounts.task.status == TaskStatus::InProgress, MeshError::InvalidState);
        require!(digest != [0; 32], MeshError::InvalidHash);
        ctx.accounts.task.result_hash = digest;
        ctx.accounts.task.status = TaskStatus::Submitted;
        emit!(ResultCommitted { task: ctx.accounts.task.key(), result_hash: digest });
        Ok(())
    }

    pub fn approve_and_release(ctx: Context<Settle>) -> Result<()> {
        require!(ctx.accounts.task.status == TaskStatus::Submitted, MeshError::InvalidState);
        let task_key = ctx.accounts.task.key();
        let bump = [ctx.accounts.task.escrow_bump];
        let seeds: &[&[u8]] = &[b"escrow", task_key.as_ref(), &bump];
        let signer = &[seeds];
        let cpi = CpiContext::new_with_signer(ctx.accounts.token_program.to_account_info(), Transfer {
            from: ctx.accounts.vault.to_account_info(),
            to: ctx.accounts.agent_token.to_account_info(),
            authority: ctx.accounts.escrow_authority.to_account_info(),
        }, signer);
        token::transfer(cpi, ctx.accounts.task.amount)?;
        ctx.accounts.task.status = TaskStatus::Settled;
        emit!(TaskStateChanged { task: task_key, status: TaskStatus::Settled });
        Ok(())
    }

    pub fn reject_and_refund(ctx: Context<Refund>) -> Result<()> {
        require!(ctx.accounts.task.status == TaskStatus::Funded || ctx.accounts.task.status == TaskStatus::InProgress || ctx.accounts.task.status == TaskStatus::Submitted, MeshError::InvalidState);
        let task_key = ctx.accounts.task.key();
        let bump = [ctx.accounts.task.escrow_bump];
        let seeds: &[&[u8]] = &[b"escrow", task_key.as_ref(), &bump];
        let signer = &[seeds];
        let amount = ctx.accounts.vault.amount;
        let cpi = CpiContext::new_with_signer(ctx.accounts.token_program.to_account_info(), Transfer {
            from: ctx.accounts.vault.to_account_info(),
            to: ctx.accounts.creator_token.to_account_info(),
            authority: ctx.accounts.escrow_authority.to_account_info(),
        }, signer);
        token::transfer(cpi, amount)?;
        ctx.accounts.task.status = TaskStatus::Refunded;
        emit!(TaskStateChanged { task: task_key, status: TaskStatus::Refunded });
        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(task_id: [u8; 32])]
pub struct CreateTask<'info> {
    #[account(mut)] pub creator: Signer<'info>,
    #[account(init, payer = creator, space = 8 + TaskAccount::INIT_SPACE, seeds = [b"task", creator.key().as_ref(), &task_id], bump)]
    pub task: Account<'info, TaskAccount>,
    pub mint: Account<'info, Mint>,
    /// CHECK: PDA used only as the vault token authority.
    #[account(seeds = [b"escrow", task.key().as_ref()], bump)]
    pub escrow_authority: UncheckedAccount<'info>,
    #[account(init, payer = creator, associated_token::mint = mint, associated_token::authority = escrow_authority)]
    pub vault: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
    pub associated_token_program: Program<'info, AssociatedToken>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct FundEscrow<'info> {
    #[account(mut, has_one = creator, has_one = mint)]
    pub task: Account<'info, TaskAccount>,
    #[account(mut)] pub creator: Signer<'info>,
    pub mint: Account<'info, Mint>,
    #[account(mut, token::mint = mint, token::authority = creator)]
    pub creator_token: Account<'info, TokenAccount>,
    /// CHECK: PDA constrained by seeds and stored bump.
    #[account(seeds = [b"escrow", task.key().as_ref()], bump = task.escrow_bump)]
    pub escrow_authority: UncheckedAccount<'info>,
    #[account(mut, associated_token::mint = mint, associated_token::authority = escrow_authority)]
    pub vault: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[derive(Accounts)]
pub struct AgentAction<'info> {
    #[account(mut, has_one = assigned_agent)]
    pub task: Account<'info, TaskAccount>,
    pub assigned_agent: Signer<'info>,
}

#[derive(Accounts)]
pub struct Settle<'info> {
    #[account(mut, has_one = creator, has_one = mint)]
    pub task: Account<'info, TaskAccount>,
    pub creator: Signer<'info>,
    pub mint: Account<'info, Mint>,
    /// CHECK: PDA constrained by seeds and stored bump.
    #[account(seeds = [b"escrow", task.key().as_ref()], bump = task.escrow_bump)]
    pub escrow_authority: UncheckedAccount<'info>,
    #[account(mut, associated_token::mint = mint, associated_token::authority = escrow_authority)]
    pub vault: Account<'info, TokenAccount>,
    #[account(mut, token::mint = mint, token::authority = task.assigned_agent)]
    pub agent_token: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[derive(Accounts)]
pub struct Refund<'info> {
    #[account(mut, has_one = creator, has_one = mint)]
    pub task: Account<'info, TaskAccount>,
    pub creator: Signer<'info>,
    pub mint: Account<'info, Mint>,
    /// CHECK: PDA constrained by seeds and stored bump.
    #[account(seeds = [b"escrow", task.key().as_ref()], bump = task.escrow_bump)]
    pub escrow_authority: UncheckedAccount<'info>,
    #[account(mut, associated_token::mint = mint, associated_token::authority = escrow_authority)]
    pub vault: Account<'info, TokenAccount>,
    #[account(mut, token::mint = mint, token::authority = creator)]
    pub creator_token: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[account]
#[derive(InitSpace)]
pub struct TaskAccount {
    pub task_id: [u8; 32],
    pub creator: Pubkey,
    pub assigned_agent: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    pub deadline: i64,
    pub status: TaskStatus,
    pub result_hash: [u8; 32],
    pub bump: u8,
    pub escrow_bump: u8,
}

#[derive(AnchorSerialize, AnchorDeserialize, Clone, Copy, PartialEq, Eq, InitSpace)]
pub enum TaskStatus { Created, Funded, InProgress, Submitted, Settled, Refunded }

#[event]
pub struct TaskCreated { pub task: Pubkey, pub creator: Pubkey, pub agent: Pubkey, pub amount: u64 }
#[event]
pub struct TaskStateChanged { pub task: Pubkey, pub status: TaskStatus }
#[event]
pub struct ResultCommitted { pub task: Pubkey, pub result_hash: [u8; 32] }

#[error_code]
pub enum MeshError {
    #[msg("Amount must be greater than zero")] InvalidAmount,
    #[msg("Deadline must be in the future")] InvalidDeadline,
    #[msg("Task is in an invalid state")] InvalidState,
    #[msg("Task deadline has passed")] Expired,
    #[msg("Result digest cannot be zero")] InvalidHash,
}
